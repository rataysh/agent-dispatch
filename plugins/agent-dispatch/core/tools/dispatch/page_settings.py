"""The settings of the live page, `<state>/page/key.json`: the secret of its link, the port, the mode; and the links they make."""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import socket
import subprocess

import dispatch_core as core
import live_page
import phone
import workshop

PORT = 8377
KEYS = {"key": str, "port": int, "network": bool, "on": bool}
PLACE = re.compile(r"/[a-z0-9][a-z0-9_-]{0,39}")  # of another page of the person at the board's address
MODES = ("local", "artifact", "tailscale")  # page_mode.py


def settings(paths) -> dict:
    """{key, port, network, on, mode} in the mode tailscale phone: {name, login}, and also: {path: port} of the person's other pages; the first time they are made: the link stays the same from then on."""
    where = live_page.folder(paths) / "key.json"
    data = core.read_json(where, None)
    if isinstance(data, dict) and all(isinstance(data.get(k), t) for k, t in KEYS.items()) and len(data["key"]) >= 32:
        return in_mode(data)
    return save(paths, {"key": secrets.token_urlsafe(32), "port": free_port(), "network": False, "on": True, "mode": MODES[0]})


def neighbours(also, port: int) -> dict:
    """{"/notes": 8500}: other local pages the person has declared; what is not whole is not declared."""
    return {k: v for k, v in (also if isinstance(also, dict) else {}).items() if PLACE.fullmatch(k) and type(v) is int and 1 <= v <= 65535 and v != port}


def in_mode(data: dict) -> dict:
    """One way out of this computer at most, whatever the file says. Settings older than the modes have none: a phone let in means tailscale."""
    who = data.get("phone") if phone.valid(data.get("phone")) else None
    mode = data["mode"] if data.get("mode") in MODES else "tailscale" if who else "local"
    if mode == "tailscale" and not who:
        mode = "local"
    also = neighbours(data.get("also"), data["port"])
    return {**{k: data[k] for k in KEYS}, **({"also": also} if also else {}), "network": data["network"] and mode == "local", "mode": mode, **({"phone": who} if mode == "tailscale" else {})}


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
