#!/usr/bin/env python3
"""Put the vault skeleton's current sentences in place of the ones that named the installer program to the owner.

Owner, 08.12.2026: «Новский — это наш внутренний софт. Клиенты вообще про него знать не должны». Two notes of the
vault skeleton sent the owner there («Теми/Про теми.md», «wiki/Wiki Map.md»); an install copies the skeleton only where
a note is missing, so the update puts the current sentences in place of those exact old ones. Every other byte stays
(line ends included); a note without the exact old sentence, a note reached through a link, or a second run changes
nothing, and one note that cannot be read leaves the other one handled.
Usage (as the agent user): vault-skeleton-wording.py <home>
"""
import os
from pathlib import Path
import stat
import sys
import tempfile

SENTENCES = {
    "obsidian-vault/Теми/Про теми.md": (
        ("(«створи тему Здоров'я і веди мене по ній») або ти сам у Novsky (Мозок → «+ Тема»).",
         "(«створи тему Здоров'я і веди мене по ній»)."),
        ("їх видно й у Novsky, і в будь-якому редакторі нотаток.", "їх видно в будь-якому редакторі нотаток."),
    ),
    "obsidian-vault/wiki/Wiki Map.md": (
        ("це те, що бачить і править власник (Novsky → Мозок).", "це те, що бачить і править власник."),
    ),
}


def rewrite(home: Path, relative: str, sentences: tuple[tuple[str, str], ...]) -> str:
    path = home / relative
    try:
        info = path.lstat()
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISREG(info.st_mode):
        return "not a plain file: left as is"
    # A folder of the vault that is a link would carry the write elsewhere (Codex, 08.12.2026).
    if Path(os.path.realpath(path)) != Path(os.path.realpath(home)) / relative:
        return "reached through a link: left as is"
    text = path.read_bytes().decode("utf-8")
    new = text
    for old, current in sentences:
        if new.count(old) == 1:
            new = new.replace(old, current)
    if new == text:
        return "unchanged"
    descriptor, temporary = tempfile.mkstemp(prefix=".wording-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as out:
            out.write(new.encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
        os.chmod(temporary, stat.S_IMODE(info.st_mode))
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return "rewritten"


def main() -> int:
    home = Path(sys.argv[1])
    failed = 0
    for relative, sentences in SENTENCES.items():
        try:
            print(relative, rewrite(home, relative, sentences))
        except (OSError, UnicodeError) as error:
            print(relative, f"not handled: {type(error).__name__}")
            failed = 1
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
