#!/usr/bin/env python3
"""Shared receipts for messages sent by tools, never proof that the human typed a message."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from zoneinfo import ZoneInfo


class AuditError(RuntimeError):
    pass


def check_hours(home: Path, confirmed: bool = False, now: datetime | None = None) -> None:
    """No default curfew. An owner's explicit send can override their configured automatic-reply hours."""
    if confirmed:
        return
    path = home / '.claude/personal-inbox/send-policy.json'
    try:
        policy = json.loads(path.read_text())
    except FileNotFoundError:
        return
    except (OSError, ValueError) as error:
        raise AuditError('правило годин надсилання не читається; не надіслано') from error
    try:
        zone = ZoneInfo(policy['timezone'])
        def minute(value):
            h, m = value.split(':')
            if len(h) != 2 or len(m) != 2 or not (0 <= int(h) < 24 and 0 <= int(m) < 60):
                raise ValueError('invalid time')
            return int(h) * 60 + int(m)
        start, end = minute(policy['quietStart']), minute(policy['quietEnd'])
        local = (now or datetime.now(zone)).astimezone(zone)
        current = local.hour * 60 + local.minute
        quiet = start <= current < end if start < end else current >= start or current < end
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise AuditError('правило годин надсилання некоректне; не надіслано') from error
    if quiet:
        raise AuditError('зараз години тиші власника; не надіслано, відклади до їх завершення')


def save(path: Path, row: dict) -> None:
    tmp = path.with_name(path.name + '.' + secrets.token_hex(6) + '.tmp')
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as handle:
            json.dump(row, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class Receipt:
    def __init__(self, home: Path, via: str, peer, text: str, source: str, name: str = '', caller: str = '',
                 consent: dict | None = None):
        outbox = home / '.claude/personal-inbox/outbox'
        outbox.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.journal = outbox / 'sent.jsonl'
        # Refuse a broken/unwritable journal before the transport sees the request.
        fd = os.open(self.journal, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        folder = outbox / 'receipts'
        folder.mkdir(mode=0o700, exist_ok=True)
        self.path = folder / (secrets.token_hex(16) + '.json')
        # caller: which agent path sent (owner-send's caller(), '' unknown), so another path can tell its send apart.
        self.row = dict(ts=time.time(), via=via, peer=peer, name=name, chars=len(text), actor='agent',
                        source=source, caller=caller, message_id='', state='uncertain', uncertain=True)
        if consent:
            self.row['consent'] = consent  # where the owner's yes came from: his request, his «так», a draft that kept it
        save(self.path, self.row)  # process death after handoff remains an uncertain attempt

    def finish(self, state: str, message_id: str = '') -> None:
        # done: when the send ended; ts stays its start (a slow WhatsApp send can land long after it, Codex 10.11.2026).
        self.row.update(state=state, message_id=str(message_id), uncertain=state == 'uncertain', done=time.time())
        save(self.path, self.row)  # authoritative even if appending the shared index fails
        if state == 'failed':
            return
        with os.fdopen(os.open(self.journal, os.O_WRONLY | os.O_APPEND | os.O_NOFOLLOW), 'a') as handle:
            handle.write(json.dumps(self.row, ensure_ascii=False) + '\n')
            handle.flush()
            os.fsync(handle.fileno())


@contextmanager
def attempt(home: Path, via: str, pending: dict, source: str, unknown):
    receipt = Receipt(home, via, pending['peer'], pending['text'], source, pending.get('name', ''), pending.get('caller', ''),
                      pending.get('consent'))
    result = {'message_id': ''}
    try:
        yield result
    except BaseException as error:
        try:
            # Cancellation/invalid response can follow an accepted write too. Only a local
            # refusal proves no handoff; do not turn an unfamiliar exception into "not sent".
            receipt.finish('failed' if isinstance(error, (SystemExit, AuditError)) else 'uncertain')
        except OSError:
            pass  # durable intent survives; never hide the transport's original outcome
        raise
    else:
        try:
            receipt.finish('sent', result['message_id'])
        except OSError as error:
            raise unknown(f'надіслано {result["message_id"]}; квитанція {receipt.path}; журнал недоступний. Не повторюй') from error


def known_ids(home: Path, via: str, peer=None) -> set[str]:
    found = set()
    if via == 'telegram' and peer is None:
        return found  # a Telegram message id alone is not a chat identity
    def matches(row):
        return row.get('via') == via and (peer is None or str(row.get('peer')) == str(peer))
    folder = home / '.claude/personal-inbox/outbox'
    try:
        with (folder / 'sent.jsonl').open() as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                    if matches(row) and row.get('message_id'):
                        found.update(str(row['message_id']).split(','))  # a Telegram album: its ids, joined
                except (ValueError, AttributeError):
                    pass
    except OSError:
        pass  # missing receipts never prove human authorship
    for path in (folder / 'receipts').glob('*.json'):
        try:
            row = json.loads(path.read_text())
            if matches(row) and row.get('state') == 'sent' and row.get('message_id'):
                found.update(str(row['message_id']).split(','))
        except (OSError, ValueError, AttributeError):
            pass
    return found


SETTLE = 180  # seconds a WhatsApp bridge must run before its archive has caught up with what the owner wrote meanwhile


def bridge_settled(folder: Path) -> bool:
    """WhatsApp, for owner-send, wa-digest and wa-chat alike: the bridge's archive answers «whose word is the newest»
    only while the bridge runs and has run SETTLE seconds. Every bridge build since 19.08 rewrites status.json every
    15 s: under 45 s old, and running by what that build reports — `connected: true` since 07.11.2026, or, from an
    older build without that field, `linked: true` (11.11.2026: a tools refresh beside an older bridge read every
    status as down and switched WhatsApp off). Its last start is the «[start] N.EPOCH.PID» line with the highest run
    number in bridge.log or link.log; no such line, or a log that cannot be read — not settled."""
    try:
        state = json.loads((Path(folder) / 'status.json').read_text(encoding='utf-8'))
        running = state['connected'] if 'connected' in state else state.get('linked')
        if running is not True or time.time() - state.get('updated', 0) >= 45:
            return False
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        return False
    starts = []
    for name in ('bridge.log', 'link.log'):
        try:
            with open(Path(folder) / name, 'rb') as log:
                log.seek(max(0, os.fstat(log.fileno()).st_size - (1 << 20)))
                starts += re.findall(rb'(?:^|\n)\[start\] ([0-9]+)\.([0-9]+)\.', log.read())
        except FileNotFoundError:
            continue
        except OSError:
            return False  # the log is there but unreadable: the fresh start may be in it
    return bool(starts) and time.time() - max((int(run), int(at)) for run, at in starts)[1] >= SETTLE


# The bridge's whatsmeow store pairs a person's two WhatsApp addresses: table whatsmeow_lid_map (lid, pn), bare user parts
# (store/sqlstore/upgrades/08-lid-mapping.sql at the whatsmeow the bridge's go.mod pins; a test holds that pin).
PAIRED = {'s.whatsapp.net': ('pn', 'lid', 'lid'), 'lid': ('lid', 'pn', 's.whatsapp.net')}


class PairUnknown(Exception):
    """The bridge's store cannot say whether this address has another one: it cannot be read (busy, damaged, a schema
    without the pairs) or names more than one pair. Restrictions then hold and what depends on the pair waits."""


class LegacyPairStore(PairUnknown):
    """A store of a bridge built before the pairs existed: it keeps no pairs table at all."""


def wa_aliases(folder: Path, jid: str) -> list[str]:
    """Paired archive addresses for reading and restrictions only. They never identify an outbound recipient."""
    user, _, server = str(jid).partition('@')
    if server not in PAIRED:
        return [jid]
    known, other, where = PAIRED[server]
    store = Path(folder) / 'session.db'
    try:
        store.stat()
    except FileNotFoundError:
        return [jid]
    except OSError as error:
        raise PairUnknown(str(error)) from None
    try:
        with closing(sqlite3.connect(store.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            # One statement, one snapshot: every pair with this address and every pair of the address it names.
            pairs = set(db.execute(f'SELECT lid, pn FROM whatsmeow_lid_map WHERE {known}=? OR {other} IN '
                                   f'(SELECT {other} FROM whatsmeow_lid_map WHERE {known}=?)', (user, user)).fetchall())
    except sqlite3.Error as error:
        legacy = isinstance(error, sqlite3.OperationalError) and str(error) == 'no such table: whatsmeow_lid_map'
        raise (LegacyPairStore if legacy else PairUnknown)(f'{type(error).__name__}: {error}') from None
    if len(pairs) > 1 or any(not lid or not pn for lid, pn in pairs):
        raise PairUnknown(f'{len(pairs)} pairs for one address' if len(pairs) > 1 else 'an empty pair')
    if not pairs:
        return [jid]
    lid, pn = pairs.pop()
    return [jid, f'{lid if where == "lid" else pn}@{where}']


def wa_restriction_keys(folder: Path, jid: str, plain: str = "", *, names=None) -> set[str]:
    """Current addresses and archive names that may restrict this destination."""
    peers = wa_aliases(folder, jid)
    if names is not None:
        labels = [names.get(peer) for peer in peers]
    else:
        try:
            with closing(sqlite3.connect((folder / "archive.db").resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                labels = [name for name, in db.execute(
                    f"SELECT name FROM chats WHERE jid IN ({','.join('?' * len(peers))})", peers)]
        except sqlite3.Error as error:
            raise PairUnknown(str(error)) from None
    return {value.strip().casefold() for value in [*peers, plain, *labels] if value}


def matches_ask_first(keys: set[str], listed: set[str]) -> bool:
    parts = {item[1:].strip() for item in listed if item.startswith("~") and item[1:].strip()}
    return bool(keys & listed) or any(part in key for part in parts for key in keys)


def wa_read_matches(folder: Path, names: dict, query: str, blocked: set) -> list:
    """Group search results by a bridge mapping, retaining each actual archive chat as a separate result."""
    query = query.strip()
    digits = re.sub(r"[\s()+-]", "", query)
    address = f"{digits}@s.whatsapp.net" if digits.isdigit() else query
    requested = wa_aliases(folder, address)
    exact = [jid for jid, name in names.items()
             if jid in requested or (name and name.strip().casefold() == query.casefold())]
    candidates = exact or [jid for jid, name in names.items()
                           if query and not digits.isdigit() and name and query.casefold() in name.casefold()]
    groups = []
    visited = set()
    for jid in candidates:
        if jid in visited:
            continue
        peers = wa_aliases(folder, jid)
        visited.update(peers)
        keys = {value.strip().casefold() for peer in peers for value in (peer, names.get(peer)) if value}
        if not blocked.intersection(keys):
            groups.append([peer for peer in peers if peer in names])
    return groups
