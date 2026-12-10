#!/usr/bin/env python3
"""Remove the install of the plugins the reviewed policy change retires.

update.sh runs it as the agent, in the window, after install-core has turned them off, with the plugin ids
preflight-maintenance-plugins.py printed: marketing-skills and superpowers (10.12.2026), and example-skills too from
Premium Kit 2026-08-15.ad3c045409ea. Each one's own
cache folder goes, every version, then its ledger record. No `claude plugin` command runs here: near the end of a
login the CLI can wipe it (kit #186). A link the agent planted could only point this at what the agent may delete
anyway; links are refused all the same.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile


PART = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")


def read_json(path: Path) -> dict:
    if not stat.S_ISREG(os.lstat(path).st_mode):
        raise ValueError(f"{path.name}: not a regular file")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: not an object")
    return value


def present_folder(path: Path) -> bool:
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise ValueError(f"{path.name}: not a plain folder")
    return True


def write_atomic(path: Path, ledger: dict) -> None:
    mode = stat.S_IMODE(os.lstat(path).st_mode)
    descriptor, temporary = tempfile.mkstemp(prefix=".installed_plugins.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(ledger, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def main(plugin_ids: list[str]) -> int:
    if not plugin_ids:
        print("usage: remove-stale-managed-plugins PLUGIN_ID...", file=sys.stderr)
        return 2
    home = Path.home()
    plugins = home / ".claude/plugins"
    try:
        policy = read_json(home / ".claude/product/managed-plugins.json")
        managed, enabled = policy.get("managed"), policy.get("enabled")
        if not isinstance(managed, list) or not isinstance(enabled, list):
            raise ValueError("managed-plugins.json: invalid policy")
        folders = {}
        for plugin_id in plugin_ids:
            plugin, _, marketplace = plugin_id.partition("@")
            if not PART.fullmatch(plugin) or not PART.fullmatch(marketplace):
                raise ValueError(f"{plugin_id}: invalid plugin id")
            if plugin_id not in managed or plugin_id in enabled:
                raise ValueError(f"{plugin_id}: the installed policy does not retire it")
            # Every folder down to the plugin's own is checked before the first change.
            chain = [home / ".claude", plugins, plugins / "cache", plugins / "cache" / marketplace]
            chain.append(chain[-1] / plugin)
            present = [present_folder(folder) for folder in chain]
            if present[-1]:
                folders[plugin_id] = chain[-1]
        ledger_path = plugins / "installed_plugins.json"
        ledger = read_json(ledger_path)
        records = ledger.get("plugins")
        if ledger.get("version") != 2 or not isinstance(records, dict):
            raise ValueError("installed_plugins.json: unsupported format")
        # The cache goes first: while a record is left, plugin-doctor fails and the window restores its snapshot.
        for folder in folders.values():
            shutil.rmtree(folder)
        recorded = [plugin_id for plugin_id in plugin_ids if plugin_id in records]
        if recorded:
            for plugin_id in recorded:
                records.pop(plugin_id, None)
            write_atomic(ledger_path, ledger)
        for plugin_id in plugin_ids:
            if plugin_id in folders or plugin_id in recorded:
                print(f"  - {plugin_id} (вимкнено комплектом)")
    except (OSError, ValueError, TypeError, UnicodeError) as error:
        # Only our own wording travels: a filesystem error names private paths in a log the owner may share.
        reason = error if isinstance(error, ValueError) else type(error).__name__
        print(f"FATAL: не вдалося прибрати вимкнений комплектом плагін: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
