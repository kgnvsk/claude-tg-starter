#!/usr/bin/env python3
"""Refuse an in-place kit update if its managed plugin contract would change.

A reviewed change is accepted; the plugins it retires are printed, one per line, for update.sh.
"""

from __future__ import annotations

import hashlib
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
# The reviewed changes of policy and contract: SHA-256 of FILES installed -> staged, and the plugins each retires.
# Premium Kit 2026-08-15.ad3c045409ea, the first build AI Dealer sent buyers on 15.08.2026 (and every build from
# 12.08), still enables example-skills@anthropic-agent-skills and requires every enabled plugin; from
# 2026-08-15.9c7da51afd24 it is managed and off and only Telegram is required. Owner, 10.12.2026: marketing-skills
# and superpowers go too (no call in 30 days on Арти, Кеш or Кнопа; the marketing list alone was 43.8K of the 71K
# characters of skills every session carried). Both earlier policies move straight to this one. In the window,
# after install-core has turned them off, update.sh removes their installs (remove-stale-managed-plugins.py) and
# plugin-doctor checks the result. A release archive and a git checkout (DEPLOY.md: git pull, then update.sh) carry
# the same policy in other bytes: build_product sorts every list, the committed managed-plugins.json keeps the
# manifest's order. Each moves to its own kind.
RELEASE = (
    "5c2a112e0f84f6b7aed96b75400a1172109ae191c11f80c21d9600455285c215",
    "21b5810ea597d3f4e6e7ecf70c62a85e674e4d61f3417bb17d541dc1c0fecad2",
)
CHECKOUT = (
    "2e6a1d859da077a8b24c0d227123785bcedb5cf6b460c69e88ebec93a0a83be3",
    "21b5810ea597d3f4e6e7ecf70c62a85e674e4d61f3417bb17d541dc1c0fecad2",
)
RETIRED = ("marketing-skills@marketingskills", "superpowers@superpowers-marketplace")
REVIEWED_TRANSITIONS = {
    (
        "42f9c48df1f55890529f8fd6ea8a93adeb53f6f3b3fd0b0a3b1b103e21f30f34",
        "c90eba47d7562312ee47957d80f235bdfc0437414edc6a7efda930479bb51598",
    ): (RELEASE, ("example-skills@anthropic-agent-skills", *RETIRED)),
    # Every release from 2026-08-15.9c7da51afd24 to 2026-12-08.c0889aa2e666.
    (
        "d7f838aadb7c5844bffd47a3268f1e9447e908f0c8980674be9b3e4d0fb87672",
        "7d077a2a8d6c3dda8237f79b7d6077db1aa1120bf4c1d6b80d01e550b0372dd4",
    ): (RELEASE, RETIRED),
    # Every commit of main from then to e23b9a48.
    (
        "7efa325ce0ac23e5bf3d54050b2914b95f7c864e7d172d29bd5b738224e9eac1",
        "7d077a2a8d6c3dda8237f79b7d6077db1aa1120bf4c1d6b80d01e550b0372dd4",
    ): (CHECKOUT, RETIRED),
}
MAX_BYTES = 1024 * 1024
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def digests(files: list[bytes]) -> tuple[str, ...]:
    return tuple(hashlib.sha256(data).hexdigest() for data in files)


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
        staged = [read_regular(staged_folder, name) for name in FILES]
        installed = [read_regular(installed_folder, name) for name in FILES]
        retired: tuple[str, ...] = ()
        if staged != installed:
            target, retired = REVIEWED_TRANSITIONS.get(digests(installed), (None, ()))
            if target != digests(staged):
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
    for plugin_id in retired:
        print(plugin_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
