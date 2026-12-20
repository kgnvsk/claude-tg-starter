#!/usr/bin/env python3
"""What every module setup an agent runs itself shares (kit-module setup <назва>).

  module-setup.py install НАЗВА КАТАЛОГ   поставити підготовлені файли в дім агента — усі або жодного
  module-setup.py check НАЗВА КАТАЛОГ     те саме порівняння без запису: чи стане install, перш ніж щось качати
  module-setup.py refresh НАЗВА КАТАЛОГ   оновлення комплекту: лише файли, які досі такі, як їх поставив комплект
  module-setup.py crontab ВИРАЗ           замінити власні рядки модуля в розкладі агента (нові — зі stdin)
  module-setup.py env-add КОНФІГ ШАБЛОН   додати в наявний конфіг налаштування шаблону, яких у ньому немає
  module-setup.py stop НАЗВА              зупинити те, що налаштування модуля тримає запущеним (приймач instagram-dm)

A module's helpers are not managed files: their owner may have edited them. `install` keeps, beside the
module's release record, the hash of every file it put in place, and replaces only a file that is missing,
already the same, or still the bytes it installed or an earlier release did (the module's known-sha256.json).
A manual setup checks the group first. A background update advances independent files and reports conflicts.
"""
from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

STATE = Path.home() / ".claude/product/modules"


def env_reader():
    """merge-env.py beside this file: the one reader of these configs. What it takes for a setting is a setting."""
    spec = importlib.util.spec_from_file_location("merge_env", Path(__file__).with_name("merge-env.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def setting(line: str, reader) -> str | None:
    """The name a line assigns, by that reader's grammar: leading whitespace and `export` included."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    if stripped.startswith("export "):
        stripped = stripped[7:].lstrip()
    name, separator, _ = stripped.partition("=")
    return name if separator and reader.ASSIGNMENT.fullmatch(name) else None


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            os.chmod(tmp.name, mode)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def released(name: str) -> dict[str, set[str]]:
    """Bytes earlier kit releases put in a module's place (modules/<name>/known-sha256.json of this kit): a copy of
    them is the kit's own even where the record names other bytes, as after a hand repair from the installed kit
    (owner-send on Brodsky and ST, 01.11.2026)."""
    try:
        listed = json.loads((Path(__file__).resolve().parents[2] / "modules" / name / "known-sha256.json")
                            .read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(listed, dict):
        return {}
    return {path: {value for value in values if isinstance(value, str)}
            for path, values in listed.items() if isinstance(values, list)}


def install(name: str, staged: Path, check: bool = False) -> int:
    if os.getenv("KIT_MODULE_RUN_ID"):
        if check:
            return 0  # an unbuilt bridge is only a placeholder
        from module_update_report import applying
        with applying(name) as row:
            return refresh(name, staged, row)
    home = Path.home()
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    record = STATE / f"{name}.files.json"
    try:
        accepted = json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}
    except (OSError, ValueError):
        accepted = {}  # a record that cannot be read vouches for nothing
    if not isinstance(accepted, dict):
        accepted = {}
    known = released(name)
    planned, conflicts = [], []
    for source in sorted(path for path in staged.rglob("*") if path.is_file() and not path.is_symlink()):
        relative = source.relative_to(staged).as_posix()
        target = home / relative
        new = digest(source)
        if target.is_symlink() or (target.exists() and not target.is_file()):
            conflicts.append(relative)
        elif target.exists() and digest(target) not in (new, accepted.get(relative), *known.get(relative, ())):
            conflicts.append(relative)
        else:
            planned.append((source, target, relative, new))
    if conflicts:
        kept = STATE / f"{name}.planned"
        shutil.rmtree(kept, ignore_errors=True)
        for relative in conflicts:
            write(kept / relative, (staged / relative).read_bytes(), 0o600)
        print(f"Модуль «{name}» не поставлено, жодного файлу не змінено: ці файли вже є і відрізняються від того, "
              "що ставив комплект (їх міг правити власник):", file=sys.stderr)
        for relative in conflicts:
            print(f"  ~/{relative}  — версія комплекту для порівняння: {kept / relative}", file=sys.stderr)
        print("Сам їх не видаляй і не замінюй. Покажи власникові цей список: якщо його правка не потрібна, він "
              "прибирає файл, і тоді налаштування можна запустити ще раз.", file=sys.stderr)
        return 3
    if check:
        return 0
    for source, target, relative, new in planned:
        write(target, source.read_bytes(), stat.S_IMODE(source.stat().st_mode))
        accepted[relative] = new
    write(record, (json.dumps(accepted, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(), 0o600)
    shutil.rmtree(STATE / f"{name}.planned", ignore_errors=True)
    return 0


def linked(path: Path) -> bool:
    """Never install through a directory link, including the comparison copy."""
    return path.resolve(strict=False) != path.absolute() or path.is_symlink()


def refresh(name: str, staged: Path, row=None) -> int:
    """Reconcile each file independently. Only stock bytes advance the trusted baseline."""
    home = Path.home()
    record = STATE / f"{name}.files.json"
    try:
        accepted = json.loads(record.read_text(encoding="utf-8")) if not linked(record) else None
    except (OSError, ValueError, RecursionError, RuntimeError):
        accepted = None
    if not isinstance(accepted, dict) or not accepted:
        if row is None:  # early refresh of a few inbox helpers, before starting the background job
            print(f"Модуль «{name}» тут не ставили (немає запису його файлів), тому оновлення його не чіпає.", file=sys.stderr)
            return 3
        accepted = {}
    if row is None:
        row = dict(updated=[], conflicts=[], preserved=[], failed=[])
    known = released(name)
    planned = STATE / f"{name}.planned"
    sources = sorted(path for path in staged.rglob("*") if path.is_file() and not path.is_symlink())
    if not sources or linked(record):
        return 4
    failures, conflicts = len(row["failed"]), len(row["conflicts"])
    for source in sources:
        relative = source.relative_to(staged).as_posix()
        target, proposal = home / relative, planned / relative
        try:
            new = digest(source)
            old = accepted.get(relative)
            unsafe = linked(target) or (target.exists() and not target.is_file())
            current = digest(target) if not unsafe and target.exists() else None
            if unsafe or (current is not None and current not in (new, old, *known.get(relative, ()))):
                # One-sided edits are safe to keep. Unknown provenance is never consent to replace.
                if not unsafe and old == new:
                    row["preserved"].append(relative)
                    if not linked(proposal):
                        proposal.unlink(missing_ok=True)
                    print(f"Збережено ~/{relative}", file=sys.stderr)
                else:
                    row["conflicts"].append(relative)
                    if linked(proposal):
                        raise PermissionError("unsafe proposal")
                    write(proposal, source.read_bytes(), 0o600)
                    row.setdefault("proposals", {})[relative] = new
                    print(f"Конфлікт ~/{relative}. Версія комплекту для порівняння у {proposal}", file=sys.stderr)
                continue
            if current != new:
                write(target, source.read_bytes(), stat.S_IMODE(source.stat().st_mode))
                if digest(target) != new:
                    raise OSError("verification failed")
                row["updated"].append(relative)
            if source.stat().st_mode & 0o111 and not os.access(target, os.X_OK):
                raise PermissionError("missing execute permission")
            accepted[relative] = new
            if not linked(proposal):
                proposal.unlink(missing_ok=True)
        except (OSError, RuntimeError) as error:
            row["failed"].append(relative)
            row["reason"] = "permissions" if isinstance(error, PermissionError) else "verify"
            print(f"Не оновлено ~/{relative} ({row['reason']})", file=sys.stderr)
    write(record, (json.dumps(accepted, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(), 0o600)
    if len(row["failed"]) > failures:
        return 4
    return 3 if len(row["conflicts"]) > conflicts else 0


def resolve(name: str, relative: str) -> int:
    """An operator has reviewed a merge. Accept only the proposed STOCK hash as its base."""
    from module_update_report import REPORT, edit
    if not re.fullmatch(r"(?:bin|ig|meta-ads)(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)+", relative):
        return 2
    record = STATE / f"{name}.files.json"
    proposal = STATE / f"{name}.planned" / relative
    target = Path.home() / relative
    try:
        last = json.loads(REPORT.read_bytes())
        if last["state"] not in ("partial", "failed"):
            return 3
        with edit(last["runId"]) as rows:
            row = next(item for item in rows if item["name"] == name)
            if (relative not in row["conflicts"] or any(linked(p) or not p.is_file() for p in (proposal, record, target))
                    or row["proposals"][relative] != digest(proposal)):
                return 3
            accepted = json.loads(record.read_bytes())
            accepted[relative] = row["proposals"][relative]
            write(record, (json.dumps(accepted, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode(), 0o600)
    except (OSError, KeyError, ValueError, TypeError, StopIteration, RuntimeError):
        return 3
    print("Базову версію комплекту підтверджено. Повтори оновлення для перевірки.")
    return 0


DIGEST_MODULES = {"ig-dm-digest": "instagram-dm", "ig-comment-digest": "instagram-dm",
                  "yt-comment-digest": "youtube-comments"}


def crontab(own: str) -> int:
    pattern = re.compile(own)
    wanted = [line for line in sys.stdin.read().splitlines() if line.strip()]
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    environment = {**os.environ, "LC_ALL": "C"}
    # Two setups at once must not each write the schedule the other has just read.
    with open(STATE / ".crontab.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        read = subprocess.run(["crontab", "-l"], capture_output=True, text=True, env=environment)
        if read.returncode == 0:
            current = read.stdout
        elif re.search(r"no crontab for", read.stderr, re.IGNORECASE):
            current = ""
        else:
            # Anything but a proven empty schedule: writing now would wipe the watchdogs and backups.
            print("Розклад агента (crontab) не прочитано, тому його не змінено: "
                  + (read.stderr.strip() or f"код {read.returncode}"), file=sys.stderr)
            return 4
        lines = current.splitlines()
        # Only a first, explicit setup may seed a digest. An update (even the first setup on an old agent)
        # or a repeat must leave the owner's times, disabled lines and deletions alone.
        updating = os.environ.get("KIT_MODULE_AFTER_UPDATE") == "1"
        keep = {name for name, module in DIGEST_MODULES.items() if pattern.search(name) and (
            updating or (STATE / module).is_file()
            or any(line.lstrip().startswith("#") and name in line for line in lines))}

        def managed(line: str) -> bool:
            return bool(pattern.search(line)) and not any(name in line for name in keep)

        wanted = [line for line in wanted if managed(line)]
        if [line for line in lines if managed(line)] == wanted:
            return 0  # already there: a rerun writes nothing
        new = "".join(line + "\n" for line in [line for line in lines if not managed(line)] + wanted)
        written = subprocess.run(["crontab", "-"], input=new, capture_output=True, text=True, env=environment)
        if written.returncode != 0:
            print("Розклад агента (crontab) не записано: " + (written.stderr.strip() or f"код {written.returncode}"),
                  file=sys.stderr)
            return 4
    return 0


def env_add(config: Path, template: Path) -> int:
    wanted = template.read_text(encoding="utf-8")
    if not config.exists():
        write(config, wanted.encode(), 0o600)
        return 0
    reader = env_reader()
    try:
        # A file the reader refuses is not guessed at: appending to it could only make it worse.
        have = set(reader.parse(config))
        current = config.read_text(encoding="utf-8")
    except (OSError, UnicodeError, ValueError) as error:
        print(f"Конфіг {config} не читається ({error}), тому в ньому нічого не змінено. Виправ цей рядок і "
              "запусти налаштування ще раз.", file=sys.stderr)
        return 5
    added: list[str] = []
    comments: list[str] = []
    for line in wanted.splitlines():
        name = setting(line, reader)
        if name is None:
            comments = comments + [line] if line.strip() else []
            continue
        if name not in have:
            have.add(name)
            added += ["", *comments, line]
        comments = []
    if added:
        # The owner's lines stay byte for byte; only what is missing is appended.
        write(config, (current + ("" if current.endswith("\n") or not current else "\n") + "\n".join(added) + "\n").encode(), 0o600)
    else:
        config.chmod(0o600)
    return 0


def receivers(home: Path) -> list[int]:
    """instagram-dm's own receivers of this user: the uvicorn ~/ig/run.sh execs, known by its arguments and its folder.
    A process that only names that command (grep, an editor) is none, and neither is root's ig-webhook service, which
    systemd would start again at once."""
    launch = [f"{home}/ig/../.venvs/instagram-dm/bin/uvicorn".encode(), b"server:app"]
    folder = os.path.realpath(home / "ig")
    found = []
    for name in os.listdir("/proc"):
        try:
            if (name.isdigit() and os.stat(f"/proc/{name}").st_uid == os.getuid()
                    and Path(f"/proc/{name}/cmdline").read_bytes().split(b"\0")[1:3] == launch
                    and os.readlink(f"/proc/{name}/cwd") == folder
                    and "/ig-webhook.service" not in Path(f"/proc/{name}/cgroup").read_text(errors="replace")):
                found.append(int(name))
        except OSError:
            continue
    return found


def stop(name: str) -> int:
    """What a module's setup keeps running as this user (instagram-dm's receiver, from its cron or its setup) stops: for
    root's ig-webhook service, which takes the port, and for an owner transfer, which waits for the agent's every process.
    1 when one is still there 10 s after the signal."""
    if name != "instagram-dm":
        return 0
    for pid in receivers(Path.home()):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 10
    while (left := receivers(Path.home())) and time.monotonic() < deadline:
        time.sleep(0.25)
    if left:
        print(f"Приймач Instagram (процес {', '.join(map(str, left))}) не зупинився", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    arguments = sys.argv[1:]
    if len(arguments) == 3 and arguments[0] == "resolve" and re.fullmatch(r"[a-z][a-z0-9-]{0,40}", arguments[1]):
        return resolve(arguments[1], arguments[2])
    if len(arguments) == 2 and arguments[0] == "stop":
        return stop(arguments[1])
    if len(arguments) == 3 and arguments[0:2] == ["stage", "personal-inbox"] and os.getenv("KIT_MODULE_RUN_ID"):
        return install(arguments[1], Path(arguments[2]))
    if len(arguments) == 3 and arguments[0] in ("install", "check") and re.fullmatch(r"[a-z][a-z0-9-]{0,40}", arguments[1]):
        return install(arguments[1], Path(arguments[2]), check=arguments[0] == "check")
    if len(arguments) == 3 and arguments[0] == "refresh" and re.fullmatch(r"[a-z][a-z0-9-]{0,40}", arguments[1]):
        return refresh(arguments[1], Path(arguments[2]))
    if len(arguments) == 2 and arguments[0] == "crontab":
        return crontab(arguments[1])
    if len(arguments) == 3 and arguments[0] == "env-add":
        return env_add(Path(arguments[1]), Path(arguments[2]))
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
