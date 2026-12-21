"""Standard-library-only client, run as the agent. Audio is decoded in its own account."""
import argparse
import json
import math
import socket
import subprocess
import sys
import time
from pathlib import Path

SOCKET = "/run/nooman-models/inference"
RATE = 16000
BLOCK = 30 * RATE * 2


def request(kind, payload=b"", timeout=15):
    with socket.socket(socket.AF_UNIX) as peer:
        peer.settimeout(timeout)
        peer.connect(SOCKET)
        peer.sendall(f"{kind} {len(payload)}\n".encode() + payload)
        with peer.makefile("rb") as stream:
            return json.loads(stream.readline(1024 * 1024))


def ready():
    try:
        return request("health", timeout=2) == "ready"
    except (OSError, ValueError):
        return False


def embed(texts, query=False):
    result = []
    for text in texts:
        try:
            v = request("query" if query else "passage", text[:8000].encode())
            if not isinstance(v, list) or len(v) != 384 or not all(math.isfinite(x) for x in v):
                return None
            result.append(v)
        except (ValueError, TypeError, OSError):
            return None
    return result


def pieces(stream):
    # Cut near a pause in the last four seconds. The client yields its queue
    # position after each piece, so a long call never monopolizes speech.
    pending = b""
    while True:
        pending += stream.read(BLOCK - len(pending))
        if not pending:
            return
        if len(pending) < BLOCK:
            yield pending
            return
        tail = memoryview(pending)[-4 * RATE * 2:].cast("h")
        step = RATE // 10
        quiet = min(range(0, len(tail) - step + 1, step),
                    key=lambda i: sum(abs(x) for x in tail[i:i+step]))
        end = BLOCK - len(tail) * 2 + 2 * quiet + step
        yield pending[:end]
        pending = pending[end:]


def transcribe(path, words):
    # Only the owner's file may be opened. No shared temporary files, URLs or playlists.
    if not path.is_file():
        raise ValueError
    proc = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file",
         "-format_whitelist", "ogg,mp3,mov,mp4,m4a,3gp,3g2,mj2,wav,flac,matroska,webm,aac,opus,amr",
         "-i", str(path.resolve()), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    offset = 0.0
    lines = []
    try:
        with proc.stdout:
            for data in pieces(proc.stdout):
                answer = request("words" if words else "voice", data, timeout=160)
                if words:
                    for word, begin, end in answer:
                        lines.append(json.dumps(dict(word=word, start=round(offset + begin/1000, 3),
                                                     end=round(offset + end/1000, 3)), ensure_ascii=False))
                elif answer:
                    lines.append(answer)
                offset += len(data) / (2 * RATE)
        if proc.wait() or not offset:
            raise ValueError
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    return ("\n" if words else " ").join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--words", action="store_true")
    parser.add_argument("--language")  # Ultra detects the language itself.
    parser.add_argument("--check", action="store_true")
    parser.add_argument("audio", nargs="?", type=Path)
    args = parser.parse_args()
    if args.check:
        for attempt in range(90):
            if ready() and embed(["local availability"], query=True):
                sys.exit(0)
            time.sleep(1)
        sys.exit("Local speech and memory service did not start")
    try:
        if not args.audio:
            raise ValueError
        print(transcribe(args.audio, args.words))
    except (OSError, TypeError, ValueError):
        sys.exit("Не вдалося розпізнати запис на сервері. Перевір файл і повтори спробу.")
