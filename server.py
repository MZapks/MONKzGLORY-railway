# -*- coding: utf-8 -*-
"""MONKzGLORY - Railway runner (personal use).
Runs `python main.py` inside a pseudo-terminal and serves it as a password-protected web terminal."""
import codecs
import fcntl
import hmac
import json
import os
import pty
import shutil
import signal
import struct
import subprocess
import termios
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from monkz_term import hub, rss_mb, T0

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("BOT_SRC", os.path.join(HERE, "bot"))
DATA = os.environ.get("DATA_DIR", "/data")
PORT = int(os.environ.get("PORT", "8080"))
TOKEN = os.environ.get("AUTH_TOKEN", "")
COLS = 80


def prepare_dir():
    """Copy code to the (volume) run dir; keep the user's *.json data files between deploys."""
    try:
        os.makedirs(DATA, exist_ok=True)
        probe = os.path.join(DATA, ".w")
        open(probe, "w").close(); os.remove(probe)
        run = os.path.join(DATA, "bot")
    except Exception:
        run = os.path.join(HERE, "run")
    os.makedirs(run, exist_ok=True)
    for name in os.listdir(SRC):
        s, d = os.path.join(SRC, name), os.path.join(run, name)
        if os.path.isdir(s):
            shutil.copytree(s, d, dirs_exist_ok=True)
        elif not (name.endswith(".json") and os.path.exists(d)):
            shutil.copy2(s, d)
    return run


RUN_DIR = None


class Bot:
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.master = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _winsize(self, cols):
        if self.master is not None:
            try:
                fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", 50, cols, 0, 0))
            except Exception:
                pass

    def start(self):
        with self.lock:
            if self.alive():
                return
            master, slave = pty.openpty()
            self.master = master
            self._winsize(COLS)
            env = dict(os.environ, TERM="xterm-256color", COLUMNS=str(COLS),
                       PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            env.pop("PORT", None)  # the bot has its own port settings
            self.proc = subprocess.Popen(
                ["python", "-u", "main.py"], cwd=RUN_DIR, env=env,
                stdin=slave, stdout=slave, stderr=slave, close_fds=True,
                preexec_fn=os.setsid)
            os.close(slave)
            threading.Thread(target=self._pump, args=(master, self.proc), daemon=True).start()

    def _pump(self, master, proc):
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        while True:
            try:
                data = os.read(master, 65536)
            except OSError:
                break
            if not data:
                break
            hub.write(dec.decode(data))
        proc.wait()
        hub.write("\r\n\x1b[93m[ bot stopped - press RESTART to run it again ]\x1b[0m\r\n")
        try:
            os.close(master)
        except OSError:
            pass

    def stop(self):
        with self.lock:
            if self.alive():
                try:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                    self.proc.wait(timeout=4)
                except Exception:
                    try:
                        os.killpg(self.proc.pid, signal.SIGKILL)
                    except Exception:
                        pass

    def restart(self):
        self.stop()
        time.sleep(0.4)
        hub.write("\x1b[2J\x1b[H")
        self.start()

    def send(self, line):
        if self.alive():
            try:
                os.write(self.master, (line + "\n").encode("utf-8"))
            except OSError:
                pass


bot = Bot()

LOGIN = b"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>MONKz GLORY</title><meta name="theme-color" content="#06020d"><meta name="color-scheme" content="dark"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><link rel="icon" type="image/png" sizes="64x64" href="/favicon.png"><link rel="icon" href="/favicon.ico" sizes="any"><link rel="apple-touch-icon" href="/icon-192.png"><link rel="manifest" href="/manifest.webmanifest"><body style="margin:0;background:#06020d;color:#e9e1ff;font:16px system-ui;display:flex;min-height:100vh;align-items:center;justify-content:center">
<form onsubmit="location.href='/?t='+encodeURIComponent(k.value);return false" style="width:min(320px,86vw);text-align:center">
<img src=/logo.png style="width:96px;border-radius:20px;box-shadow:0 0 40px #a855f7aa"><h3 style="letter-spacing:4px">MONKz GLORY</h3>
<input id=k type=password placeholder="access token" autofocus style="width:100%;box-sizing:border-box;padding:14px;border-radius:12px;border:1px solid #6d28d9;background:#12081f;color:#fff">
<button style="margin-top:12px;width:100%;padding:14px;border:0;border-radius:12px;background:linear-gradient(90deg,#7c3aed,#a855f7);color:#fff;font-weight:700">ENTER</button></form>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self, q):
        return bool(TOKEN) and hmac.compare_digest(q.get("t", [""])[0].encode(), TOKEN.encode())

    def _file(self, name, ctype):
        with open(os.path.join(SRC, "ui", name), "rb") as f:
            self._send(200, ctype, f.read())

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if u.path in ("/font.ttf", "/font-bold.ttf"):
            return self._file(u.path[1:], "font/ttf")
        if u.path in ("/favicon.ico", "/favicon.png", "/icon-192.png", "/icon-512.png"):
            return self._file(u.path[1:], "image/x-icon" if u.path.endswith(".ico") else "image/png")
        if u.path == "/manifest.webmanifest":
            return self._send(200, "application/manifest+json", json.dumps({
                "name": "MONKz GLORY", "short_name": "MONKz", "start_url": "/",
                "display": "standalone", "background_color": "#06020d", "theme_color": "#06020d",
                "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                          {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}]}).encode())
        if u.path == "/logo.png":
            return self._file("logo.png", "image/png")
        if u.path == "/health":
            return self._send(200, "text/plain", b"ok")
        if not self._authed(q):
            return self._send(200 if u.path == "/" else 403, "text/html; charset=utf-8",
                              LOGIN if u.path == "/" else b"")
        if u.path == "/out":
            try:
                pos = int(q.get("pos", ["0"])[0])
            except ValueError:
                pos = 0
            end, data, reset = hub.read_from(pos)
            return self._send(200, "application/json", json.dumps(
                {"pos": end, "data": data, "reset": reset,
                 "up": int(time.time() - T0), "mem": rss_mb()}).encode())
        return self._file("terminal.html", "text/html; charset=utf-8")

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        if not self._authed(q):
            return self._send(403, "text/plain", b"")
        n = int(self.headers.get("Content-Length", "0") or 0)
        try:
            data = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
        except Exception:
            data = {}
        if u.path == "/in":
            line = str(data.get("line", ""))
            if bot.alive():
                bot.send(line)
            else:
                bot.restart()
        elif u.path == "/size":
            global COLS
            try:
                COLS = max(20, min(200, int(data.get("cols", 80))))
                bot._winsize(COLS)
            except Exception:
                pass
        elif u.path == "/ctl":
            a = data.get("a")
            if a == "restart":
                threading.Thread(target=bot.restart, daemon=True).start()
            elif a == "stop":
                threading.Thread(target=bot.stop, daemon=True).start()
        self._send(200, "application/json", b"{}")


def main():
    global RUN_DIR
    if not TOKEN or len(TOKEN) < 8:
        raise SystemExit("Set a variable AUTH_TOKEN (min 8 characters) in Railway -> Variables.")
    RUN_DIR = prepare_dir()
    bot.start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    srv.daemon_threads = True
    print("web terminal on", PORT, "data dir", RUN_DIR, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
