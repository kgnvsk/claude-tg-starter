"""Stateless inference. No profile files, URLs, paths or model names accepted from clients."""
import itertools
import json
import os
import pwd
import queue
import socket
import socketserver
import struct
import threading
from concurrent.futures import Future
from pathlib import Path

import numpy as np
import onnxruntime as rt
from tokenizers import Tokenizer
from transcribe_cpp import Model

SOCKET = Path("/run/nooman-models/inference")
MODELS = Path("/opt/nooman-models/models")
THREADS = min(4, len(os.sched_getaffinity(0)))
LIMIT = 32 * 16000 * 2


class Embeddings:
    def __init__(self):
        options = rt.SessionOptions()
        options.intra_op_num_threads = min(2, THREADS)
        options.inter_op_num_threads = 1
        self.model = rt.InferenceSession(str(MODELS / "model_int8.onnx"), options,
                                         providers=["CPUExecutionProvider"])
        self.keys = [x.name for x in self.model.get_inputs()]
        self.tokenizer = Tokenizer.from_file(str(MODELS / "tokenizer.json"))

    def __call__(self, kind, payload):
        # Keep the existing FTS offsets. Pool all overlapping windows, including
        # the tail of a long passage. E5 expects a query / passage prefix even for Cyrillic.
        prefix = self.tokenizer.encode(kind + ":", add_special_tokens=False).ids
        tokens = self.tokenizer.encode(payload.decode(), add_special_tokens=False).ids
        capacity = 510 - len(prefix)
        vector = np.zeros(384, np.float32)
        for start in range(0, max(1, len(tokens)), capacity - 48):
            window = tokens[start:start + capacity]
            ids = np.asarray([[0, *prefix, *window, 2]], dtype=np.int64)
            arrays = {"input_ids": ids, "attention_mask": np.ones_like(ids),
                      "token_type_ids": np.zeros_like(ids)}
            hidden = self.model.run(None, {k: arrays[k] for k in self.keys})[0]
            vector += hidden.mean(axis=1)[0] * max(1, len(window) - (48 if start else 0))
            if start + capacity >= len(tokens):
                break
        norm = np.linalg.norm(vector)
        if not np.isfinite(norm) or norm < 1e-8:
            raise ValueError
        return (vector / norm).tolist()


class Speech:
    def __init__(self):
        self.model = Model(MODELS / "parakeet-ultra-Q8_0.gguf", backend="cpu")
        self.session = self.model.session(n_threads=THREADS)

    def __call__(self, kind, payload):
        audio = np.frombuffer(payload, dtype="<i2").astype(np.float32) / 32768
        result = self.session.run(audio, timestamps="word" if kind == "words" else "auto")
        if kind == "words":
            return [[w.text, w.t0_ms, w.t1_ms] for w in result.words]
        return result.text.strip()


class Worker:
    """One bounded job per client per lane. New searches pass background indexing."""
    def __init__(self, infer):
        self.infer = infer
        self.jobs = queue.PriorityQueue(32)
        self.sequence = itertools.count()
        threading.Thread(target=self.run, daemon=True).start()

    def submit(self, kind, payload):
        answer = Future()
        self.jobs.put_nowait((kind == "passage", next(self.sequence), answer, kind, payload))
        return answer.result(timeout=150)

    def run(self):
        while True:
            _, _, answer, kind, payload = self.jobs.get()
            try:
                answer.set_result(self.infer(kind, payload))
            except Exception:
                answer.set_exception(ValueError("inference failed"))
            finally:
                del payload, answer
                self.jobs.task_done()


def allowed(uid):
    if uid == 0:
        return True
    try:
        return Path(f"/etc/nooman-models/{uid}.local").read_text().strip() == pwd.getpwuid(uid).pw_name
    except (OSError, KeyError):
        return False


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(10)
        # One request, one peer and one response on the original connection.
        _, uid, _ = struct.unpack("3i", self.connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if not allowed(uid):
            return
        kind, raw_size = self.rfile.readline(32).decode("ascii").split()
        size = int(raw_size)
        if kind == "health" and size == 0:
            self.wfile.write(b'"ready"\n')
            return
        if kind not in ("voice", "words", "query", "passage"):
            return
        speech = kind in ("voice", "words")
        if not 0 < size <= (LIMIT if speech else 32768):
            return
        lane = (uid, "speech" if speech else kind)
        with self.server.lock:
            if self.server.active.count(lane) >= 2:
                return
            self.server.active.append(lane)
        try:
            payload = self.rfile.read(size)
            if len(payload) != size:
                return
            result = (self.server.speech if speech else self.server.memory).submit(kind, payload)
            self.wfile.write(json.dumps(result, ensure_ascii=False, allow_nan=False).encode() + b"\n")
        finally:
            with self.server.lock:
                self.server.active.remove(lane)


class Server(socketserver.ThreadingUnixStreamServer):
    request_queue_size = 32
    daemon_threads = True

    def process_request(self, request, address):
        if not self.slots.acquire(False):
            request.close()
            return
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass  # Never include a recording or request body in system logs.


if __name__ == "__main__":
    speech, memory = Speech(), Embeddings()
    speech("voice", b"\0" * 32000)
    memory("query", b"health")
    SOCKET.unlink(missing_ok=True)
    with Server(str(SOCKET), Handler) as server:
        server.speech, server.memory = Worker(speech), Worker(memory)
        server.lock, server.active, server.slots = threading.Lock(), [], threading.BoundedSemaphore(40)
        # Every peer is authenticated in handle() by its kernel identity.
        SOCKET.chmod(0o666)
        server.serve_forever()
