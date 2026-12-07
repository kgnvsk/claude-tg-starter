#!/usr/bin/env python3
"""Refuse an in-place kit update if its managed plugin contract would change."""

from __future__ import annotations

import os
from pathlib import Path
import json
import re
import stat
import sys


FILES = (
    "managed-plugins.json",
    "plugin-contract.json",
)
MAX_BYTES = 1024 * 1024
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def reject_constant(_value: str) -> None:
    raise ValueError("nonfinite number")


def pinned_telegram_source(data: bytes) -> dict[str, object]:
    value = json.loads(
        data.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )
    if not isinstance(value, dict) or set(value) != {
        "schemaVersion", "pluginId", "supportedVersion", "upstream", "golden"
    }:
        raise ValueError("invalid Telegram contract")
    golden = value["golden"]
    if (
        not isinstance(golden, dict)
        or set(golden) != {"serverSha256"}
        or not isinstance(golden["serverSha256"], str)
        or SHA256.fullmatch(golden["serverSha256"]) is None
    ):
        raise ValueError("invalid Telegram golden")
    # The kit's reviewed server.ts golden may advance on an ordinary update;
    # plugin identity, version, and the pinned upstream source may not.
    del value["golden"]
    return value


def policy_directory(base: Path, names: tuple[str, ...]) -> int:
    # Root reads the agent's home here, the licence preflight while the agent still runs: each folder below the base
    # is opened from its parent without following a link the agent could plant, and every file comes from that one
    # folder (Codex, 07.12.2026).
    descriptor = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    for name in names:
        try:
            step = os.open(name, DIRECTORY, dir_fd=descriptor)
        finally:
            os.close(descriptor)
        descriptor = step
    return descriptor


def read_regular(directory: int, name: str) -> bytes:
    descriptor = os.open(
        name,
        os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC,
        dir_fd=directory,
    )
    try:
        info = os.fstat(descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("unsupported policy file")
        data = os.read(descriptor, MAX_BYTES + 1)
        if len(data) > MAX_BYTES or len(data) != info.st_size:
            raise ValueError("unstable policy file")
        return data
    finally:
        os.close(descriptor)


def main(arguments: list[str]) -> int:
    if len(arguments) != 2:
        print("usage: preflight-maintenance-plugins KIT HOME", file=sys.stderr)
        return 2
    kit, home = map(Path, arguments)
    opened: list[int] = []
    try:
        opened.append(policy_directory(kit, ("assets", "product")))
        opened.append(policy_directory(home, (".claude", "product")))
        staged_folder, installed_folder = opened
        for name in FILES:
            staged = read_regular(staged_folder, name)
            installed = read_regular(installed_folder, name)
            if staged != installed:
                raise ValueError("plugin contract changed")
        staged_source = pinned_telegram_source(
            read_regular(staged_folder, "telegram-plugin-compat.json")
        )
        installed_source = pinned_telegram_source(
            read_regular(installed_folder, "telegram-plugin-compat.json")
        )
        if staged_source != installed_source:
            raise ValueError("Telegram plugin source changed")
    except (OSError, ValueError, UnicodeError):
        print(
            "FATAL: plugin policy/contract migration requires a separate "
            "reviewed procedure; ordinary kit update did not start",
            file=sys.stderr,
        )
        return 2
    finally:
        for descriptor in opened:
            os.close(descriptor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
