#!/usr/bin/env python3
"""The server of the dispatcher's live page: one per machine, only for looking. `ensure` starts it; `python3 page_server.py <state>` is the server itself.

What protects it, since the page shows private things:
- only GET, two addresses: the page and its data; nothing here writes or runs a command of the person;
- a long random secret in the path (`<state>/page/key.json`, 0600), compared in constant time; without it every address answers the same refusal;
- by default only this computer (127.0.0.1). `dispatch page --network on` opens it to the local network, and then too only to private addresses;
- Host must be the address the request came to or this computer's name: a foreign site cannot reach it through its own domain name;
- nothing from outside, no cache, no referrer; the browser is told so in the headers. Texts reach the page as data and are never read as HTML.
It leaves by itself: `dispatch off`, other settings, another version of the code, the state folder is gone.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import live_page  # noqa: E402
import switch  # noqa: E402
import workshop  # noqa: E402

HERE = Path(__file__).resolve().parent
PORT = 8377
AT_ONCE = 24  # connections; more are closed at once
FRESH_SEC = 4  # the terminals are asked no more often, however many tabs are open
SERVED = "served.json"
KEYS = {"key": str, "port": int, "network": bool, "on": bool}


# ---------------------------------------------------------------- settings


def settings(paths) -> dict:
    """{key, port, network, on}; the first time they are made: the link stays the same from then on."""
    where = live_page.folder(paths) / "key.json"
    data = core.read_json(where, None)
    if isinstance(data, dict) and all(isinstance(data.get(k), t) for k, t in KEYS.items()) and len(data["key"]) >= 32:
        return data
    return save(paths, {"key": secrets.token_urlsafe(32), "port": free_port(), "network": False, "on": True})


def save(paths, data: dict) -> dict:
    workshop.private(paths.state)
    where = live_page.folder(paths)
    tmp = where / f".key.{secrets.token_hex(6)}"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as f:
        json.dump(data, f)
    tmp.replace(where / "key.json")
    return data


def free_port() -> int:
    for port in range(PORT, PORT + 20):
        with socket.socket() as s, contextlib.suppress(OSError):
            s.bind(("127.0.0.1", port))
            return port
    return PORT


def computer() -> str:
    """This computer's name in the local network: unlike the address, it does not change."""
    name = ""
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        name = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5).stdout.strip()
    return (name or socket.gethostname().split(".")[0]).lower() + ".local"


def address() -> str:
    """The address in the local network, "" — none. Nothing is sent: the system only picks the way."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s, contextlib.suppress(OSError):
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.connect(("<broadcast>", 9))
        return s.getsockname()[0]
    return ""


def links(data: dict) -> list[str]:
    hosts = [computer(), address()] if data["network"] else ["127.0.0.1"]
    return [f"http://{h}:{data['port']}/{data['key']}/" for h in hosts if h]


# ---------------------------------------------------------------- one server per machine


def running(paths) -> bool:
    """The server holds the lock while it lives."""
    where = live_page.folder(paths)
    with open(where / "server.lock", "a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def mark(data: dict) -> dict:
    """The settings a server works with, without the secret itself."""
    return {**data, "key": hashlib.sha256(data["key"].encode()).hexdigest()}


def serves(paths, data: dict) -> bool:
    """The server that answers now has these settings, it is not the previous one on its way out."""
    return core.read_json(live_page.folder(paths) / SERVED, None) == mark(data)


def alive(paths) -> bool:
    """The state is there. Not only its folder: a server that starts while the state is being deleted would make that again and stay for ever."""
    return paths.runs.is_dir() and not core.is_off(paths)


def ensure(paths) -> None:
    """The page is there while the dispatcher works. A failure here never stops the dispatcher: `dispatch page` tells about it. UML_PAGE=0 — no page (tests)."""
    with contextlib.suppress(OSError, ValueError, core.DispatchError):
        if os.environ.get("UML_PAGE") != "0" and alive(paths) and settings(paths)["on"] and not running(paths):
            subprocess.Popen([sys.executable, "-B", str(Path(paths.hub) / "tools/dispatch/page_server.py"), str(paths.state)], cwd="/", start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def keep(state: Path) -> None:
    """For the plugin's hooks: they know only the state, and the code to run is the engine's."""
    ensure(core.Paths(state=state, hub=state / "core"))


def made_of(paths) -> tuple:
    """Changes when the settings or the code do."""
    files = [live_page.folder(paths) / "key.json", core.HUB / workshop.FILE, HERE / "page.html", *sorted(HERE.glob("*.py")), *sorted(HERE.glob("*.json"))]
    out = []
    for path in files:
        with contextlib.suppress(OSError):
            st = path.stat()
            out.append((path.name, st.st_mtime_ns, st.st_ino))
    return tuple(out)


# ---------------------------------------------------------------- the server


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, paths, data: dict, sh=None):
        self.paths, self.data, self.sh = paths, data, sh or core.Shell()
        self.sh.terms = self.sh.terms or paths.state / "terms"
        self.names = {"127.0.0.1", "localhost"} | ({computer()} if data["network"] else set())
        self.room, self.lock, self.seen = threading.BoundedSemaphore(AT_ONCE), threading.Lock(), (0.0, None)
        super().__init__(("0.0.0.0" if data["network"] else "127.0.0.1", data["port"]), Handler)

    def server_bind(self):  # the ordinary one asks the network for this computer's name
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address

    def process_request(self, request, client_address):
        if not self.room.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.room.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.room.release()

    def handle_error(self, request, client_address):
        """A broken connection is nobody's business; there is no log: the address holds the secret."""

    def view(self) -> dict:
        with self.lock:
            asked, snap = self.seen
            if time.monotonic() - asked > FRESH_SEC or not asked:
                try:
                    snap = core.snapshot(self.sh)
                except core.DispatchError:
                    snap = None
                self.seen = (time.monotonic(), snap)
        return live_page.view(self.paths, snap, time.time())


class Handler(BaseHTTPRequestHandler):
    timeout = 10
    server_version, sys_version = "page", ""

    def log_message(self, *args):
        pass

    def allowed(self) -> bool:
        """Who asks and by which name; the secret is looked at separately."""
        peer = ipaddress.ip_address(self.client_address[0])
        host, _, port = (self.headers.get("Host") or "").strip().lower().rpartition(":")
        names = self.server.names | ({self.connection.getsockname()[0]} if self.server.data["network"] else set())
        return (peer.is_loopback or self.server.data["network"] and peer.is_private) and port == str(self.server.server_port) and host in names \
            and len(self.headers.get_all("Host") or []) == 1

    def do_GET(self):
        key, _, rest = self.path.partition("?")[0].removeprefix("/").partition("/")
        if not self.allowed() or not hmac.compare_digest(key.encode(), self.server.data["key"].encode()) or rest not in ("", "data"):
            return self.send_error(403)
        if rest == "data":
            return self.give(200, json.dumps(self.server.view(), ensure_ascii=False), "application/json")
        nonce = secrets.token_urlsafe(16)
        self.give(200, (HERE / "page.html").read_text(encoding="utf-8").replace("{{nonce}}", nonce), "text/html", nonce)

    def send_error(self, code, message=None, explain=None):
        self.give(code if code in (400, 403, 408, 414, 431) else 405, "Refused.\n", "text/plain")

    def give(self, code: int, text: str, kind: str, nonce: str = "") -> None:
        body = text.encode()
        own = f"script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; connect-src 'self'; img-src data:; " if nonce else ""
        self.send_response(code)
        for name, value in (("Content-Type", f"{kind}; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("Content-Security-Policy", f"default-src 'none'; {own}base-uri 'none'; form-action 'none'; frame-ancestors 'none'"),
                            ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cross-Origin-Resource-Policy", "same-origin"),
                            ("X-Frame-Options", "DENY"), ("X-Robots-Tag", "noindex")):
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)


def serve(paths, wait: float = 5.0, every: float = 1.0) -> int:
    """Until there is a reason to leave. The previous server may still be leaving: its lock is waited for."""
    if not alive(paths):
        return 0
    try:
        with core.file_lock(live_page.folder(paths) / "server.lock", wait=wait):
            data, was, native = settings(paths), made_of(paths), switch.in_claude()
            trouble = live_page.folder(paths) / "trouble.txt"
            try:
                server = Server(paths, data)
            except OSError as e:
                trouble.write_text(f"port {data['port']}: {e.strerror or e}\n", encoding="utf-8")
                return 1
            trouble.unlink(missing_ok=True)
            core.write_json(live_page.folder(paths) / SERVED, mark(data))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            while data["on"] and alive(paths) and made_of(paths) == was and not (native and not switch.in_claude()):
                time.sleep(every)
            server.shutdown()
            server.server_close()
    except core.Busy:
        pass
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("page_server: only the state folder; to look at the page — `dispatch page`")
    sys.exit(serve(core.Paths(state=Path(sys.argv[1]))))
