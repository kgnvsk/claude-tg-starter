#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


SKILL_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
AGENT_FILE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDERS = (
    "AGENT_NAME", "OWNER_NAME", "OWNER_TG_USERNAME", "OWNER_CHAT_ID",
    "BOT_USERNAME", "TIMEZONE", "CALENDAR_EMAIL", "DEPLOY_DATE",
    "AGENT_HOME", "AGENT_SERVICE", "AGENT_USER",
)
# One snapshot per skill keeps the baseline small and treats added owner files
# as edits too. A changed skill is never partially overlaid with kit files.
Snapshot = dict[str, tuple[str, int, bytes]]


# These skills as they shipped until 26.12.2026 and since: only upstream's own tests left them. An owner's edit of one is
# kept over this change as over none; any later change of the skill is a conflict again (Codex, 26.12.2026).
ONLY_TESTS_LEFT = {
    "39b1373f3e024ae5d7681a209daac491f254fa842a7d90f49133e0a710279c92":
        "55519719a26c51449392f152af08cf4b0708fe57da13457d0d0ff6233e6099f3",  # faceless-explainer
    "b4a551d09faa08738c9b428e07750c067450cd0e6a4741dfa1b57015e605f800":
        "c435d8a2959d64b1635342c27709069c55d7e8444ee67497ac1460b7005dca8b",  # general-video
    "bcb82c3d30343b432a3746b8604700455deccce2ab31fc41f2965b5ad9229324":
        "6bab3048e7eaa162398f6ecd74f641d8ebab72053033c531d6dccdeecb4c6e1a",  # hyperframes-animation
    "45de26fc7048afee5534bb5a2c86e68d890f98e5b7306b0f29734e1d43ff3116":
        "f36ea95a2669a360c40196bab1341c5f976bb9a4e46b05cfa3f7edd47eba6b10",  # hyperframes-creative
    "031f6384eb71b83f866715ccf401c8ff22929ad8f656f563d40ec9845f8c643b":
        "65913862ff79a2f5fde403b7c80ff2c2af7a6ff675626bd4c5bcaf761b8f6efd",  # media-use
    "35f59d99fe9a9aae37a1d0a381f04ac2e05fdbafd4a162c47023e89e20ff7ea3":
        "0e97b6e458c5e877eca2b1fa069625cc155351c24b97d4e7d970f7e4c7b5a386",  # pr-to-video
    "ab8be384bc9c971ca20f3e3634f3e882165098d58d8d620689eb245c70d3f6dd":
        "0cbbbb62dc4047f6ff90b2c3b15838709040818db9908d31fcea3951deff61ed",  # product-launch-video
    "0a8a647b43eebc6dc4afaca37ce02086546c1c403316b74cb447be9fa64c1649":
        "1e07890d4bcaeb8a100abe61c93a0089e634eb0a3ef9f1401e3e1bd42985a5b6",  # remotion-to-hyperframes
    "0b638048d373a7ab165f25d05a3d5a8aca95ab5a4718e71c3d1db0df8ba1cae3":
        "62ad23154cffc25aee4768ac2f405c1e1fb2d9beb1077229cd8750ef34fd6cf0",  # talking-head-recut
}


class PolicyError(ValueError):
    pass


HYPERFRAMES_SKILLS = frozenset((
    "embedded-captions", "faceless-explainer", "figma", "general-video", "hyperframes",
    "hyperframes-animation", "hyperframes-cli", "hyperframes-core", "hyperframes-creative",
    "hyperframes-keyframes", "hyperframes-registry", "media-use", "motion-graphics",
    "music-to-video", "pr-to-video", "product-launch-video", "remotion-to-hyperframes",
    "slideshow", "talking-head-recut",
))
HYPERFRAMES_KIT_NOTICE = (
    "> **Kit-managed HyperFrames:** Read the bundled workflow and domain skills. "
    "Do not install, refresh, or prune skills with HyperFrames or a generic skill installer, "
    "including when CLI output suggests it. Prefix project initialization with "
    "`HYPERFRAMES_SKIP_SKILLS=1`; `--skip-skills` alone is ignored. "
    "If a workflow is missing, follow `/hyperframes` → `references/skill-lifecycle.md`; "
    "do not reconstruct it from memory."
)
HYPERFRAMES_KIT_LIFECYCLE = """# Kit-managed skill lifecycle

The kit bundles the selected HyperFrames workflows and domain skills together.
Read those installed files before starting a task; first use requires no skill download.
The kit installer records and reconciles their baseline, preserving owner edits and disabled skills.

## Project initialization

Prefix every init command with HYPERFRAMES_SKIP_SKILLS=1, for example:

```bash
HYPERFRAMES_SKIP_SKILLS=1 npx hyperframes init my-video --non-interactive --example blank
```

The --skip-skills flag alone is ignored by this CLI. The environment variable prevents
init from replacing the installed skill set. It does not skip project scaffolding.
Ignore standalone skill-install, freshness, or recovery suggestions printed by the CLI;
they describe an upstream installation, not this kit-managed installation.
Do not run HyperFrames skill installers, updates, pruning, or generic skill installers.

## Missing workflow or incomplete bundled assets

Check the selected kit/module and the installed and disabled skill lists first.
Do not silently enable a deliberately disabled skill or overwrite owner modifications.
For a selected, enabled skill that is missing or incomplete, use the normal kit update
or repair route with the kit's verified package and managed-skill reconciliation.
The kit's own skill and module selection governs what is installed; there is no separate
HyperFrames setup module. If this kit does not include the requested workflow, report
that missing capability and use the existing kit/module selection route. Do not fetch
an upstream replacement, copy files over a managed baseline, or invent a setup command.
"""


def claude_managed_skill(name: str, relative: str, payload: bytes) -> bytes:
    """Project pinned upstream skills into Claude's kit-owned installation.

    Leave the shared upstream tree and the frozen Codex builder untouched. This
    same projection is used before server baseline hashing and native payload hashing.
    """
    if name == "team-access" and relative == "SKILL.md":
        text = re.sub(r"(?m)^  Якщо роль змінює суперадміністратор,[^\n]*(?:\n  [^\n]+)*",
            "  У корпоративній особистій розмові окремо призначений адміністратор налаштувань працює через "
            "`mcp__corporate__business_settings`, коли шлюз надав цей інструмент. Для складу й кількості людей "
            "прочитай `team_list`. Для зміни ролі виклич `team_preview` й дочекайся приватного підтвердження. "
            "Роль суперадміністратора сама по собі дає доступ до робочих ресурсів. Якщо інструмента немає, "
            "поясни, що власник може перевірити склад у своєму чаті. Шлях власника через оболонку призначений "
            "тільки для його підтвердженого доручення.", payload.decode("utf-8"), count=1)
        return text.replace("Для суперадміністратора лишається його приватний `settings-preview` → `settings-confirm`.",
            "Призначений адміністратор налаштувань використовує `settings_overview` та `settings_preview` "
            "у наданому шлюзом інструменті у своєму приватному чаті.").encode()
    if name == "video-craft" and relative == "SKILL.md":
        return payload.replace(" Use ПЕРШИМ на будь-яке прохання зробити відео чи reel.".encode(), b"", 1)
    if name not in HYPERFRAMES_SKILLS:
        return payload
    if name == "media-use" and relative == "scripts/lib/bundled-sfx-provider.mjs":
        return payload.replace(b"npx hyperframes skills update media-use", b"normal kit update or repair of media-use").replace(
            b"hyperframes skills update media-use", b"normal kit update or repair of media-use")
    if not relative.endswith(".md"):
        return payload
    text = payload.decode("utf-8")
    if name == "hyperframes" and relative == "references/skill-lifecycle.md":
        return HYPERFRAMES_KIT_LIFECYCLE.encode()
    # A photo is cut out by GPT, never by a local model (owner, 17.12.2026); matting of video stays with HyperFrames.
    text = re.sub(r"(?:(?:npx )?hyperframes )?remove-background (\S+) -o ([^\s`)]+\.png)",
        r'~/bin/codex-image-cutout \1 "$PWD/\2"', text)
    text = text.replace("`hyperframes remove-background in.png` (u2net)",
        "video: `hyperframes remove-background in.mp4`; photo: `~/bin/codex-image-cutout`")
    if name == "hyperframes" and relative == "SKILL.md":
        text = text.replace("selects and installs", "selects and reads")
        text = text.replace("available before lazy-installed workflow skills are present", "included with the bundled workflow skills")
        text = re.sub(r"## 4\. Install and enter the workflow\n.*?(?=\n## 5\.)",
            "## 4. Read and enter the bundled workflow\n\nRead the selected installed workflow and its core domain skills. "
            "No first-task installation or freshness check is needed. For missing files, follow "
            "`references/skill-lifecycle.md` and the normal kit update or repair route.\n", text, flags=re.S)
    text = re.sub(r"^> \*\*First, keep this skill fresh.*$", "", text, flags=re.M)
    text = re.sub(r"Before relying on this workflow, run:\n\n```bash\nnpx hyperframes skills update general-video\n```\n\n"
        r"A successful no-op means the skill is current\. Surface an update failure instead of continuing from memory\.",
        "Read this bundled workflow before relying on it; no first-task skill installation is required.", text)
    text = text.replace("First run `npx hyperframes skills update <workflow-name>`.", "First read that bundled workflow.")
    text = text.replace("and workflow skills install lazily. Before reaching across, run `npx hyperframes skills update <that-workflow>` with the bare name.",
        "and are bundled by the kit. Before reaching across, read that installed workflow; use the kit lifecycle route if it is missing.")
    text = text.replace("installing it first per the SKILL.md's install step", "reading its bundled files per SKILL.md's entry step")
    text = text.replace("`init` checks the installed skills against the latest on GitHub and updates the global set if any are out of date.",
        "Guarded `init` scaffolds the project and leaves kit-managed skills unchanged.")
    if name == "hyperframes-cli" and relative == "references/init-and-scaffold.md":
        text = text.replace("and install AI coding skills", "without replacing kit-managed AI coding skills")
        text = re.sub(r"^- `--skip-skills` .*?$", "- `--skip-skills` alone is ignored; always set `HYPERFRAMES_SKIP_SKILLS=1` for kit-managed skills.", text, flags=re.M)
        if "## skills\n" in text:
            text = text.split("## skills\n", 1)[0] + "## Kit-managed skills\n\nRead `/hyperframes` → `references/skill-lifecycle.md`. " \
                "Use the bundled skills; standalone CLI installation or recovery hints do not apply.\n"
    if name == "hyperframes-animation" and relative == "adapters/animate-text.md":
        text = text.replace("When a beat needs a deterministic text animation, load the upstream skill alongside this one:",
            "Use this optional skill only if it is already available and permitted by the kit or owner. Otherwise use the bundled motion techniques below.")
        text = text.replace("```bash\n# In your project root, install the upstream skill into .agents/skills/\nnpx skills add pixel-point/animate-text\n```\n\n", "")
    # Per-command prefix works even when each Bash tool call starts a new shell.
    text = re.sub(r"\b(?:(HYPERFRAMES_SKIP_SKILLS=1) )?(?:npx )?hyperframes init\b",
        lambda match: match.group() if match.group(1) else "HYPERFRAMES_SKIP_SKILLS=1 " + match.group(), text)
    if relative == "SKILL.md" and HYPERFRAMES_KIT_NOTICE not in text:
        text = re.sub(r"\A(---\n.*?\n---\n)", lambda match: match.group() + "\n" + HYPERFRAMES_KIT_NOTICE + "\n", text, count=1, flags=re.S)
    if re.search(r"npx\s+(?:hyperframes(?:@\S+)?\s+skills\b|skills\s+add\b)", text):
        raise PolicyError(f"unadapted upstream skill installer: {name}/{relative}")
    return text.encode("utf-8")


def check_path(path: Path) -> None:
    """Do not read/write through symlinked roots, parents, or metadata files."""
    absolute = path.absolute()
    for part in (*reversed(absolute.parents), absolute):
        try:
            info = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise PolicyError(f"символічне посилання у шляху навичок: {part}")
        if part != absolute and not stat.S_ISDIR(info.st_mode):
            raise PolicyError(f"батьківський шлях навичок не є каталогом: {part}")
        if part == absolute and not stat.S_ISDIR(info.st_mode) and (
            not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
        ):
            raise PolicyError(f"небезпечний тип файла навичок: {part}")


def load_policy(path: Path) -> dict[str, object]:
    check_path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise PolicyError(f"cannot read managed skill policy: {error}") from error
    if not isinstance(data, dict):
        raise PolicyError("managed skill policy must be an object")
    if set(data) - {"preservedAbsent"} != {"schemaVersion", "selected", "managed"}:
        raise PolicyError("managed skill policy has unexpected keys")
    if (
        isinstance(data["schemaVersion"], bool)
        or data["schemaVersion"] != 1
    ):
        raise PolicyError("managed skill policy schemaVersion must equal 1")
    for field in ("selected", "managed", "preservedAbsent"):
        values = data.get(field, [])
        if (
            not isinstance(values, list)
            or any(
                not isinstance(value, str)
                or not SKILL_NAME.fullmatch(value)
                for value in values
            )
            or len(values) != len(set(values))
        ):
            raise PolicyError(
                f"managed skill policy {field} must contain unique skill names"
            )
    if not set(data["selected"]).issubset(set(data["managed"])):
        raise PolicyError("selected skills must be a subset of managed skills")
    if not set(data.get("preservedAbsent", [])).issubset(set(data["selected"])):
        raise PolicyError("preserved absent skills must be selected skills")
    return data


def write_policy(path: Path, policy: dict[str, object]) -> None:
    check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        dir=path.parent,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                policy,
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            handle.write("\n")
            handle.flush()
            # By the open file, not by its name: the temporary name is in the agent's folder and could be
            # swapped for a link.
            os.fchmod(handle.fileno(), 0o600)
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_baseline(path: Path, *, agent_files: bool = False) -> dict[str, str]:
    check_path(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise PolicyError("не вдалося прочитати контрольні суми навичок") from error
    if (
        not isinstance(data, dict)
        or set(data) != {"schemaVersion", "entries"}
        or type(data["schemaVersion"]) is not int
        or data["schemaVersion"] != 1
        or not isinstance(data["entries"], dict)
        or any(
            not (
                (name in {"README.md", "roles"} or AGENT_FILE.fullmatch(name))
                if agent_files else (name == "manifest.json" or SKILL_NAME.fullmatch(name))
            )
            or not isinstance(digest, str)
            or not SHA256.fullmatch(digest)
            for name, digest in data["entries"].items()
        )
    ):
        raise PolicyError("некоректні контрольні суми навичок")
    return data["entries"]


def snapshot(path: Path, *, render: bool = False, claude_skill: bool = False) -> Snapshot | None:
    check_path(path)
    if not path.exists():
        return None
    result: Snapshot = {}

    def visit(item: Path, relative: str) -> None:
        info = item.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISDIR(info.st_mode):
            result[relative] = ("directory", mode, b"")
            for child in sorted(item.iterdir()):
                visit(child, f"{relative}/{child.name}" if relative else child.name)
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
            with os.fdopen(os.open(item, flags), "rb") as handle:
                payload = handle.read()
            if claude_skill:
                payload = claude_managed_skill(path.name, relative, payload)
            if render and re.search(rb"\{\{[A-Z_]+\}\}", payload):
                for name in PLACEHOLDERS:
                    payload = payload.replace(
                        ("{{" + name + "}}").encode(), os.environ.get(name, "").encode()
                    )
                if re.search(rb"\{\{[A-Z_]+\}\}", payload):
                    raise PolicyError(f"незаповнений шаблон навички: {item}")
            result[relative] = ("file", mode, payload)
        else:
            raise PolicyError(f"символічне посилання або небезпечний файл навички: {item}")

    visit(path, "")
    return result


def checksum(value: Snapshot | None) -> str | None:
    if value is None:
        return None
    entries = [
        [name, kind, mode, hashlib.sha256(payload).hexdigest()]
        for name, (kind, mode, payload) in sorted(value.items())
    ]
    return hashlib.sha256(json.dumps(entries, ensure_ascii=True).encode()).hexdigest()


def retain_restrictive_modes(live: Snapshot, target: Snapshot) -> Snapshot:
    """Keep an accepted owner's private permissions on replaced kit entries."""
    adjusted = dict(target)
    for name, (kind, mode, payload) in target.items():
        previous = live.get(name)
        if previous is None:
            continue
        live_kind, live_mode, _ = previous
        if live_kind == kind and live_mode & ~mode == 0:
            adjusted[name] = kind, live_mode, payload
    return adjusted


def install_snapshot(path: Path, value: Snapshot | None) -> None:
    """Stage complete content before replacing a verified, unchanged skill."""
    check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".managed-skill-", dir=path.parent) as temporary:
        stage = Path(temporary) / "next"
        if value is not None:
            for relative, (kind, mode, payload) in value.items():
                target = stage / relative if relative else stage
                if kind == "directory":
                    target.mkdir()
                else:
                    target.write_bytes(payload)
                target.chmod(mode)
        check_path(path)
        previous = Path(temporary) / "previous"
        if path.exists():
            path.rename(previous)
        try:
            if value is not None:
                stage.rename(path)
        except OSError:
            if previous.exists():
                previous.rename(path)
            raise


def reconcile(
    skills_root: Path,
    policy_path: Path,
    state_path: Path,
    source_root: Path | None = None,
    baseline_path: Path | None = None,
    *,
    check: bool = False,
    external_root: Path | None = None,
) -> dict[str, object]:
    policy = load_policy(policy_path)
    baseline_path = baseline_path or state_path.with_name("managed-skills-baseline.json")
    baseline = load_baseline(baseline_path)
    disabled_root = skills_root.with_name(skills_root.name + ".disabled")
    check_path(state_path)
    previous_managed: set[str] = set()
    if state_path.exists():
        previous = load_policy(state_path)
        previous_managed = set(previous["managed"])

    selected = set(policy["selected"])
    if source_root is None:
        # The original three-argument API only reconciles skill names; its
        # absence of a source directory does not retire the installed manifest.
        selected.add("manifest.json")
    targets: dict[str, Snapshot] = {}
    if source_root is not None:
        check_path(source_root)
        if not source_root.is_dir():
            raise PolicyError("каталог вихідних навичок відсутній")
        for name in sorted(selected | {"manifest.json"}):
            value = snapshot(source_root / name, render=True, claude_skill=True)
            if value is not None:
                targets[name] = value
    if external_root is not None:
        if source_root is None:
            raise PolicyError("--external-source потребує --source")
        check_path(external_root)
        if external_root.exists() and not external_root.is_dir():
            raise PolicyError("каталог зовнішніх навичок не є каталогом")
        for name in sorted(selected):
            # External skills contain their own example/template markers. Only
            # first-party sources use this installer's profile substitutions.
            value = snapshot(external_root / name, claude_skill=True)
            if value is not None:
                if name in targets:
                    raise PolicyError(f"навичка оголошена у двох джерелах: {name}")
                targets[name] = value
            if name not in targets or targets[name].get("SKILL.md", (None,))[0] != "file":
                raise PolicyError(f"оголошена навичка відсутня в комплекті: {name}")

    managed = set(policy["managed"]) | previous_managed | set(baseline)
    if "slack-personal" in managed and "slack-personal" not in selected:
        # Slack is no longer bundled. Keep the existing guide where an owner or a
        # corporate profile still has an integration, without reading any tokens.
        home = skills_root.parent.parent
        profiles = (home / ".local/state/telegram-integrations").glob("user-*/slack/.config/slack-personal")
        if any((folder / config).exists() for folder in (home / ".config/slack-personal", *profiles)
               for config in ("app.json", "token.json", "pending.json")):
            managed.discard("slack-personal")
    result, next_baseline = reconcile_entries(
        skills_root, targets, (managed - selected) | set(targets), baseline,
        disabled_root=disabled_root, check=check,
    )
    if not check:
        if source_root is not None or baseline_path.exists():
            write_policy(baseline_path, {"schemaVersion": 1, "entries": next_baseline})
        # Record only this reconciliation's accepted absence, so the final
        # doctor still catches files lost after installation or reconciliation.
        policy.pop("preservedAbsent", None)
        absent = sorted(name for name, action in result["actions"].items()
                        if action == "preserve-absence" and name in selected)
        if absent:
            policy["preservedAbsent"] = absent
        write_policy(state_path, policy)
    return result


def reconcile_entries(
    root: Path,
    targets: dict[str, Snapshot],
    managed: set[str],
    baseline: dict[str, str],
    *,
    disabled_root: Path | None = None,
    check: bool = False,
) -> tuple[dict[str, object], dict[str, str]]:
    """One checksum planner/applicator for skill trees and subagent files."""
    for directory in (root, disabled_root):
        if directory is None:
            continue
        check_path(directory)
        if directory.exists() and not directory.is_dir():
            raise PolicyError(f"корінь керованих файлів не є каталогом: {directory}")
    if disabled_root is not None and disabled_root.exists():
        # The later default-off step also visits custom skills. Refuse an
        # ambiguous pair now so it cannot replace the owner's disabled copy.
        for entry in disabled_root.iterdir():
            if not entry.name.startswith(".") and entry.is_dir() and (root / entry.name).is_dir():
                raise PolicyError(f"конфлікт навички {entry.name}: одночасно ввімкнена й вимкнена копії")
    actions: dict[str, str] = {}
    changes: dict[str, tuple[Path, str | None, Snapshot | None]] = {}
    next_baseline = dict(baseline)
    for name in sorted(managed | set(targets)):
        active = root / name
        disabled = disabled_root / name if disabled_root is not None else None
        check_path(active)
        if disabled is not None:
            check_path(disabled)
        if disabled is not None and active.exists() and disabled.exists():
            raise PolicyError(f"конфлікт навички {name}: одночасно ввімкнена й вимкнена копії")
        destination = disabled if disabled is not None and disabled.exists() else active
        live_snapshot = snapshot(destination)
        live = checksum(live_snapshot)
        target = targets.get(name)
        previous = baseline.get(name)
        if target is not None and live_snapshot is not None and live == previous:
            target = retain_restrictive_modes(live_snapshot, target)
        desired = checksum(target)
        if live == desired:
            action = "same"
        elif target is None:
            action = "remove" if previous is not None and live == previous else "preserve-retired"
        elif previous is None:
            action = "install" if live is None else "conflict"
        elif live == previous:
            action = "update"
        elif live is None and name == "manifest.json":
            # The skill inventory belongs to the kit, not to the owner: a missing
            # manifest.json is reinstalled whatever release the baseline remembers
            # (skill-doctor refuses to finish without it; two agents,
            # 19.09.2026, stayed on an old kit because their baseline named a
            # third revision and the absence read as a conflict).
            action = "install"
        elif desired == previous or desired == ONLY_TESTS_LEFT.get(previous, ""):
            # A missing skill stays the owner's removal.
            action = "preserve-absence" if live is None else "preserve"
        else:
            action = "conflict"
        actions[name] = action
        if action in {"install", "update", "remove"}:
            changes[name] = destination, live, target
        if action in {"same", "install", "update", "remove"}:
            if desired is None:
                next_baseline.pop(name, None)
            else:
                next_baseline[name] = desired

    conflicts = [name for name, action in actions.items() if action == "conflict"]
    if conflicts:
        raise PolicyError("конфлікт навичок або субагентів; файли збережено, копіювання не почалось: " + ", ".join(conflicts))
    result: dict[str, object] = {"actions": actions}
    if check:
        return result, next_baseline
    # Recheck the complete mutation set before its first write. Staging protects
    # each replacement; this is not a transaction over the rest of install-core.
    for destination, live, _ in changes.values():
        if checksum(snapshot(destination)) != live:
            raise PolicyError(f"навичка змінилася після перевірки: {destination.name}")
    for destination, _, target in changes.values():
        install_snapshot(destination, target)
    for name, action in actions.items():
        if action.startswith("preserve"):
            print(f"керовані файли збережено без змін: {name} ({action})", file=sys.stderr)
    return result, next_baseline


def reconcile_agents(
    agents_root: Path,
    source_root: Path,
    baseline_path: Path,
    active_roles: str,
    *,
    check: bool = False,
) -> dict[str, object]:
    baseline = load_baseline(baseline_path, agent_files=True)
    check_path(agents_root)
    check_path(source_root)
    if not source_root.exists():
        if baseline:
            raise PolicyError("каталог субагентів відсутній у комплекті")
        return {}
    if source_root.exists() and not source_root.is_dir():
        raise PolicyError("каталог субагентів не є каталогом")
    targets: dict[str, Snapshot] = {}
    managed = set(baseline)
    for source in sorted(source_root.glob("*.md")):
        if source.name != "README.md" and not AGENT_FILE.fullmatch(source.name):
            raise PolicyError(f"неприпустиме ім’я субагента: {source.name}")
        value = snapshot(source)
        if value is None or value[""][0] != "file":
            raise PolicyError(f"субагент має бути звичайним файлом: {source.name}")
        targets[source.name] = value
    base_names = set(targets)
    selected_roles = {name.strip() for name in active_roles.split(",") if name.strip()}
    if selected_roles != {"all"} and any(not SKILL_NAME.fullmatch(name) for name in selected_roles):
        raise PolicyError("некоректний список ACTIVE_ROLES")
    roles_root = source_root / "roles"
    check_path(roles_root)
    if roles_root.exists() and not roles_root.is_dir():
        raise PolicyError("каталог ролей не є каталогом")
    active_names: set[str] = set()
    for source in sorted(roles_root.glob("*.md")):
        if not AGENT_FILE.fullmatch(source.name) or source.name in base_names:
            raise PolicyError(f"неприпустиме або повторне ім’я ролі: {source.name}")
        value = snapshot(source)
        if value is None or value[""][0] != "file":
            raise PolicyError(f"роль має бути звичайним файлом: {source.name}")
        managed.add(source.name)
        if selected_roles == {"all"} or source.stem in selected_roles:
            targets[source.name] = value
            active_names.add(source.name)
        elif source.name not in baseline:
            # A legacy role can be removed when its exact shipped bytes and
            # mode still match. Keep edited files regardless of their marker.
            shipped = checksum(value)
            if checksum(snapshot(agents_root / source.name)) == shipped:
                baseline[source.name] = shipped
    # Old installers briefly copied the raw role catalog into the live tree.
    # It is safe to remove only when it still matches this shipped catalog;
    # a marker alone cannot prove that an owner has not edited it.
    raw_roles = agents_root / "roles"
    check_path(raw_roles)
    if raw_roles.exists():
        managed.add("roles")
        shipped = checksum(snapshot(roles_root))
        if shipped is not None and checksum(snapshot(raw_roles)) == shipped:
            baseline.setdefault("roles", shipped)
    result, next_baseline = reconcile_entries(agents_root, targets, managed, baseline, check=check)
    if not check:
        write_policy(baseline_path, {"schemaVersion": 1, "entries": next_baseline})
    result["activeRoles"] = len(active_names)
    result["removedRoles"] = sum(
        action == "remove" and name not in base_names and name.endswith(".md")
        for name, action in result["actions"].items()
    )
    return result


def seed_baseline(
    skills_root: Path,
    policy_path: Path,
    baseline_path: Path,
    old_source: Path,
    source: Path,
    *,
    old_external: Path | None = None,
    external: Path | None = None,
    keep_live: frozenset[str] = frozenset(),
    take_kit: frozenset[str] = frozenset(),
) -> tuple[dict[str, list[str]], bool]:
    """First baseline, or the missing part of one, for an agent installed before baselines existed.

    Without one, every kit skill that changed since the install reads as an owner
    edit and stops install-core inside the window (one agent, 07.10.2026: 34 skills on a
    kit of 14.08). A skill whose live bytes equal the trusted old kit's render is the
    kit's and takes the new version; a skill changed outside the kit is seeded only
    by the owner's explicit choice: keep the live copy or take the kit's. Anything
    else leaves the baseline unwritten.
    """
    # An existing baseline is only completed: its entries never change. A first run that
    # stopped on an unresolved skill, or a baseline without some managed skill, takes
    # the owner's later choices for the missing names alone (Codex, review of 24460c38).
    existing = load_baseline(baseline_path)
    policy = load_policy(policy_path)
    disabled_root = skills_root.with_name(skills_root.name + ".disabled")
    names = set(policy["managed"]) | {"manifest.json"}
    unknown = sorted((keep_live | take_kit) - names)
    if unknown or keep_live & take_kit:
        raise PolicyError("рішення лише для керованих навичок і одне на навичку: " + ", ".join(unknown or sorted(keep_live & take_kit)))

    def candidate(name: str, first_party: Path, third_party: Path | None, *, current: bool = False) -> Snapshot | None:
        value = snapshot(first_party / name, render=True, claude_skill=current)
        if value is None and third_party is not None and name != "manifest.json":
            value = snapshot(third_party / name, claude_skill=current)
        return value

    entries: dict[str, str] = {}
    report: dict[str, list[str]] = {"same": [], "kit": [], "keptLive": [], "takeKit": [], "unresolved": []}
    for name in sorted(names - set(existing)):
        # The planner keeps a disabled skill where it is and updates that copy;
        # the seed reads the same copy and refuses an ambiguous pair before writing.
        active, disabled = skills_root / name, disabled_root / name
        check_path(active)
        check_path(disabled)
        if active.exists() and disabled.exists():
            raise PolicyError(f"конфлікт навички {name}: одночасно ввімкнена й вимкнена копії")
        live_snapshot = snapshot(disabled if disabled.exists() else active)
        if live_snapshot is None:
            continue
        live = checksum(live_snapshot)
        target = candidate(name, source, external, current=True)
        old = candidate(name, old_source, old_external)
        if target is not None and checksum(target) == live:
            kind, value = "same", live
        elif old is not None and checksum(old) == live:
            kind, value = "kit", live
        elif name in keep_live and target is not None:
            kind, value = "keptLive", checksum(target)
        elif name in take_kit:
            kind, value = "takeKit", live
        else:
            kind, value = "unresolved", None
        report[kind].append(name)
        if value is not None:
            entries[name] = value
    if report["unresolved"]:
        return report, False
    write_policy(baseline_path, {"schemaVersion": 1, "entries": {**existing, **entries}})
    return report, True


def seed_agents_baseline(
    agents_root: Path,
    baseline_path: Path,
    old_source: Path,
    source: Path,
    active_roles: str,
    *,
    keep_live: frozenset[str] = frozenset(),
    take_kit: frozenset[str] = frozenset(),
) -> tuple[dict[str, list[str]], bool]:
    """First subagent baseline for an agent installed before it.

    Premium Kit keeps the subagent baseline from release 2026-09-06.fcc6bcef3b04. Without one, every base or role
    subagent the kit changed since reads as an owner edit and stops install-core inside the window (agents installed
    from the archives of 16.08 and 02.09, 07.12.2026). As for skills: a subagent whose live bytes and mode equal the
    trusted old kit's file is the kit's and takes the new version; one changed outside the kit is seeded only by the
    owner's explicit choice, keep the live copy or take the kit's; anything else leaves the baseline unwritten.
    Only what reconcile_agents installs is seeded, the base subagents and the active roles: it keeps or removes an
    inactive role without a baseline by itself. An existing baseline is refused, never completed: the kits that wrote
    one read it themselves, and a choice made for the new kit would change what they do on a role switch or after a
    rollback (Codex, review of e8594356); the kits before it copied the catalog and never read one.
    """
    check_path(baseline_path)
    if baseline_path.exists():
        raise PolicyError("база субагентів уже є: засів лише для агента, встановленого до неї")
    selected = {name.strip() for name in active_roles.split(",") if name.strip()}
    if selected != {"all"} and any(not SKILL_NAME.fullmatch(name) for name in selected):
        raise PolicyError("некоректний список ACTIVE_ROLES")

    def kit_files(root: Path) -> dict[str, Path]:
        # Base subagents, then the active roles: a role is installed beside them under its own name.
        check_path(root)
        check_path(root / "roles")
        files = {item.name: item for item in sorted(root.glob("*.md"))} if root.is_dir() else {}
        if (root / "roles").is_dir():
            for item in sorted((root / "roles").glob("*.md")):
                if selected == {"all"} or item.stem in selected:
                    files.setdefault(item.name, item)
        return files

    check_path(agents_root)
    targets, olds = kit_files(source), kit_files(old_source)
    unknown = sorted((keep_live | take_kit) - set(targets))
    if unknown or keep_live & take_kit:
        raise PolicyError("рішення лише для керованих субагентів і одне на субагента: "
                          + ", ".join(unknown or sorted(keep_live & take_kit)))
    entries: dict[str, str] = {}
    report: dict[str, list[str]] = {"same": [], "kit": [], "keptLive": [], "takeKit": [], "unresolved": []}
    for name in sorted(targets):
        live = checksum(snapshot(agents_root / name))
        if live is None:
            continue
        target = checksum(snapshot(targets[name]))
        if target == live:
            kind, value = "same", live
        elif name in olds and checksum(snapshot(olds[name])) == live:
            kind, value = "kit", live
        elif name in keep_live:
            kind, value = "keptLive", target
        elif name in take_kit:
            kind, value = "takeKit", live
        else:
            kind, value = "unresolved", None
        report[kind].append(name)
        if value is not None:
            entries[name] = value
    if report["unresolved"]:
        return report, False
    policy = {"schemaVersion": 1, "entries": entries}
    # Written only if the window's own planner accepts it: a catalog it refuses, or a conflict left, writes nothing.
    with tempfile.TemporaryDirectory() as scratch:
        trial = Path(scratch) / baseline_path.name
        write_policy(trial, policy)
        reconcile_agents(agents_root, source, trial, active_roles, check=True)
    write_policy(baseline_path, policy)
    return report, True


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "seed":
        parser = argparse.ArgumentParser(description="Перша база навичок для інсталяції, старшої за неї")
        parser.add_argument("skills_root", type=Path)
        parser.add_argument("policy_path", type=Path)
        parser.add_argument("baseline_path", type=Path)
        parser.add_argument("--old-source", type=Path, required=True)
        parser.add_argument("--old-external", type=Path)
        parser.add_argument("--source", type=Path, required=True)
        parser.add_argument("--external-source", type=Path)
        parser.add_argument("--keep-live", default="")
        parser.add_argument("--take-kit", default="")
        args = parser.parse_args(argv[1:])
        names = lambda value: frozenset(item for item in value.split(",") if item)
        try:
            report, written = seed_baseline(
                args.skills_root, args.policy_path, args.baseline_path, args.old_source, args.source,
                old_external=args.old_external, external=args.external_source,
                keep_live=names(args.keep_live), take_kit=names(args.take_kit))
        except (PolicyError, OSError) as error:
            print(f"помилка засіву навичок: {error}", file=sys.stderr)
            return 2
        print(json.dumps({"written": written, **report}, ensure_ascii=False, sort_keys=True))
        return 0 if written else 1
    if argv and argv[0] == "seed-agents":
        parser = argparse.ArgumentParser(description="Перша база субагентів для інсталяції, старшої за неї")
        parser.add_argument("agents_root", type=Path)
        parser.add_argument("baseline_path", type=Path)
        parser.add_argument("--old-source", type=Path, required=True)
        parser.add_argument("--source", type=Path, required=True)
        parser.add_argument("--active-roles", default="")
        parser.add_argument("--keep-live", default="")
        parser.add_argument("--take-kit", default="")
        args = parser.parse_args(argv[1:])
        names = lambda value: frozenset(item for item in value.split(",") if item)
        try:
            report, written = seed_agents_baseline(
                args.agents_root, args.baseline_path, args.old_source, args.source, args.active_roles,
                keep_live=names(args.keep_live), take_kit=names(args.take_kit))
        except (PolicyError, OSError) as error:
            print(f"помилка засіву субагентів: {error}", file=sys.stderr)
            return 2
        print(json.dumps({"written": written, **report}, ensure_ascii=False, sort_keys=True))
        return 0 if written else 1
    agents_mode = bool(argv and argv[0] == "agents")
    parser = argparse.ArgumentParser(description="Обережне оновлення керованих навичок і субагентів")
    if agents_mode:
        parser.add_argument("agents_root", type=Path)
        parser.add_argument("source_root", type=Path)
        parser.add_argument("baseline_path", type=Path)
        parser.add_argument("--active-roles", default="")
        parser.add_argument("--check", action="store_true")
        args = parser.parse_args(argv[1:])
        try:
            result = reconcile_agents(args.agents_root, args.source_root, args.baseline_path,
                                      args.active_roles, check=args.check)
        except (PolicyError, OSError) as error:
            print(f"помилка оновлення субагентів: {error}", file=sys.stderr)
            return 2
        if args.check:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        elif result:
            print(f"рольові субагенти: активних {result['activeRoles']}, знято {result['removedRoles']}")
        return 0
    parser.add_argument("skills_root", type=Path)
    parser.add_argument("policy_path", type=Path)
    parser.add_argument("state_path", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--external-source", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = reconcile(args.skills_root, args.policy_path, args.state_path,
                           args.source, args.baseline, check=args.check, external_root=args.external_source)
    except (PolicyError, OSError) as error:
        print(f"помилка оновлення керованих навичок: {error}", file=sys.stderr)
        return 2
    if args.check:
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
