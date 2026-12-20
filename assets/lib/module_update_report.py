"""One private, atomic progress report per agent. Only paths and fixed reason codes cross to Novsky."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

STATE = Path.home() / ".claude/product/modules"
REPORT = STATE / "update-report.json"
NAMES = {"instagram-dm", "youtube-comments", "personal-inbox", "meta-ads", "channel-publishing"}


def atomic(path, data, mode):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.close()
            os.chmod(tmp.name, mode)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def state_of(rows):
    states = {m["status"] for m in rows}
    if states == {"pending"}:
        return "pending"
    if states & {"pending", "running"}:
        return "running"
    if states == {"failed"}:
        return "failed"
    return "partial" if states & {"failed", "conflict"} else "complete"


@contextmanager
def edit(run, initial=None):
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,100}", run):
        raise SystemExit("Некоректна позначка оновлення")
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / ".update.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        report = initial or json.loads(REPORT.read_bytes())
        if report["runId"] != run:
            raise SystemExit("Вже заплановано інше оновлення")
        if initial is None and os.getenv("KIT_MODULE_KIT"):
            release = json.loads((Path(os.environ["KIT_MODULE_KIT"]) / "RELEASE.json").read_bytes())
            if report["releaseId"] != release["releaseId"]:
                raise SystemExit("Комплект уже замінено")
        yield report["modules"]
        report.update(updatedAt=int(time.time()), state=state_of(report["modules"]))
        atomic(REPORT, (json.dumps(report, separators=(",", ":")) + "\n").encode(), 0o600)


def start(run, release, *names):
    if not names or not set(names) <= NAMES or len(set(names)) != len(names):
        raise SystemExit("Некоректний список модулів")
    rows = [dict(name=n, status="pending", updated=[], conflicts=[], preserved=[], failed=[]) for n in names]
    with edit(run, dict(schema=1, releaseId=release, runId=run, modules=rows)):
        pass


@contextmanager
def applying(name):
    with edit(os.environ["KIT_MODULE_RUN_ID"]) as rows:
        row = next(m for m in rows if m["name"] == name)
        if row["status"] != "running":
            raise SystemExit("Модуль вже не оновлюється")
        yield row
        row["verified"] = True


def finish(row, code):
    verified = row.pop("verified", False)
    if code in (124, 137):
        row.update(status="failed", reason="timeout")
    elif row["failed"]:
        row.update(status="failed", reason=row.get("reason", "verify"))
    elif code == 3 or (not code and row["conflicts"]):
        if not row["conflicts"] and row["name"] in ("channel-publishing", "meta-ads"):
            # Setup declined an ambiguous existing destination before staging anything.
            row["conflicts"].append("bin/claw-publish" if row["name"] == "channel-publishing" else "meta-ads")
        row.update(status="conflict", reason="conflict")
    elif code or not verified:
        row.update(status="failed", reason="setup" if code else "verify")
    else:
        row.update(status="preserved" if row["preserved"] else "updated")


def main(action, run, arg, *args):
    if action == "start":
        start(run, arg, *args)
        return
    with edit(run) as rows:
        if action == "abort":
            for row in rows:
                if row["status"] in ("pending", "running"):
                    row.pop("verified", None)
                    row.update(status="failed", reason=arg)
            return
        row = next(m for m in rows if m["name"] == arg)
        if action == "begin" and row["status"] == "pending":
            row.update(status="running")
        elif action == "finish" and row["status"] == "running":
            if args[0] == "missing":
                row.update(status="failed", reason="missing")
            else:
                finish(row, int(args[0]))
            print(row["status"])
        else:
            raise SystemExit("Невірний стан модуля")


if __name__ == "__main__":
    main(*sys.argv[1:])
