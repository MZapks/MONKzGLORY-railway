# -*- coding: utf-8 -*-
"""Tiny in-app terminal: replaces sys.stdout/stderr/stdin and serves a browser terminal on 127.0.0.1."""
import collections
import io
import json
import os
import sys
import threading
import time
import queue
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

MAX_CHARS = 1_500_000


class Hub:
    """Output buffer. Stored as chunks, so writes are O(1) and reads only touch NEW data."""

    def __init__(self):
        self.lock = threading.Lock()
        self.chunks = collections.deque()   # (absolute_start, text)
        self.base = 0                       # absolute offset of first kept chunk
        self.end = 0                        # absolute offset after last char
        self.inq = queue.Queue()

    def write(self, s):
        if not s:
            return
        with self.lock:
            self.chunks.append((self.end, s))
            self.end += len(s)
            while self.end - self.base > MAX_CHARS and len(self.chunks) > 1:
                self.chunks.popleft()
                self.base = self.chunks[0][0]

    def read_from(self, pos):
        with self.lock:
            reset = False
            if pos < self.base:
                pos, reset = self.base, True
            if pos >= self.end:
                return self.end, "", reset
            parts = []
            for start, text in reversed(self.chunks):
                parts.append(text)
                if start <= pos:
                    first_start = start
                    break
            parts.reverse()
            data = "".join(parts)
            return self.end, data[pos - first_start:], reset


hub = Hub()
T0 = time.time()


def rss_mb():
    try:
        with open('/proc/self/status') as f:
            for ln in f:
                if ln.startswith('VmRSS:'):
                    return int(ln.split()[1]) // 1024
    except Exception:
        pass
    return 0


class TermOut:
    encoding = "utf-8"
    errors = "replace"

    def write(self, s):
        if isinstance(s, (bytes, bytearray)):
            s = bytes(s).decode("utf-8", "replace")
        s = str(s)
        hub.write(s)
        return len(s)

    def flush(self):
        pass

    def isatty(self):
        return True

    def writable(self):
        return True

    def reconfigure(self, **kw):
        pass

    def fileno(self):
        raise io.UnsupportedOperation("fileno")


class TermIn:
    encoding = "utf-8"
    errors = "replace"

    def readline(self, *a):
        line = hub.inq.get()
        hub.write(line + "\n")  # echo what the user typed
        return line + "\n"

    def read(self, *a):
        return self.readline()

    def isatty(self):
        return True

    def readable(self):
        return True

    def fileno(self):
        raise io.UnsupportedOperation("fileno")


def install():
    sys.stdout = TermOut()
    sys.stderr = TermOut()
    sys.stdin = TermIn()


def serve(bot_dir, port, token):
    html_path = os.path.join(bot_dir, "ui", "terminal.html")

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _ok(self, ctype, body):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _deny(self):
            self.send_response(403)
            self.end_headers()

        def _authed(self, q):
            return q.get("t", [""])[0] == token

        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path in ("/font.ttf", "/font-bold.ttf"):   # public, not sensitive
                with open(os.path.join(bot_dir, "ui", u.path[1:]), "rb") as f:
                    return self._ok("font/ttf", f.read())
            if not self._authed(q):
                return self._deny()
            if u.path == "/out":
                try:
                    pos = int(q.get("pos", ["0"])[0])
                except ValueError:
                    pos = 0
                end, data, reset = hub.read_from(pos)
                body = json.dumps({"pos": end, "data": data, "reset": reset,
                                   "up": int(time.time() - T0), "mem": rss_mb()}).encode("utf-8")
                return self._ok("application/json", body)
            if u.path == "/logo.png":
                with open(os.path.join(bot_dir, "ui", "logo.png"), "rb") as f:
                    return self._ok("image/png", f.read())
            with open(html_path, "rb") as f:
                return self._ok("text/html; charset=utf-8", f.read())

        def do_POST(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if not self._authed(q):
                return self._deny()
            n = int(self.headers.get("Content-Length", "0") or 0)
            try:
                data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except Exception:
                data = {}
            if u.path == "/in":
                hub.inq.put(str(data.get("line", "")))
            elif u.path == "/size":
                try:
                    os.environ["COLUMNS"] = str(max(20, min(200, int(data.get("cols", 80)))))
                except Exception:
                    pass
            self._ok("application/json", b"{}")

    srv = ThreadingHTTPServer(("127.0.0.1", int(port)), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="monkz-term-http", daemon=True).start()
    return srv
