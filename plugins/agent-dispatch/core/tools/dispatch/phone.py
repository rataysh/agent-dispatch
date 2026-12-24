"""The live page on the person's phone through Tailscale: is it safe to let it in now. Only reads what Tailscale says; installs, signs in and switches on nothing.

`tailscale serve` on this computer takes https from the person's own devices and hands it to the page at 127.0.0.1. Code can check: Tailscale is fresh and connected, the name
is this computer's, https is on, nothing goes to the internet (Funnel), the root of port 443 leads to the page, and beside it there are only pages the person has declared (`dispatch page --also`): the
same address, a path, a server that does not listen beyond this computer. The door of such a page is its own business. It cannot see the access rule and the approval of devices:
these are the person's, and the answer says so. Who comes through is decided for each request (`comes`), page_server asks.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess

APP = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
OLDEST = (1, 104, 4)  # older ones have known holes in `tailscale serve`: TS-2026-008, -016, -017
NAME = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?\.[a-z0-9]([a-z0-9-]*[a-z0-9])?\.ts\.net")
UNSEEN = "This command cannot see the access rule and the approval of devices: check in the Tailscale console that the phone may reach only port 443 of this computer"

PROXY = ("forwarded", "x-forwarded-", "x-real-ip", "tailscale-", "via")  # beginnings of the headers a proxy adds


class Unknown(Exception):
    """Tailscale did not answer: nothing is allowed on a guess."""


def program() -> str:
    found = shutil.which("tailscale") or (APP if os.access(APP, os.X_OK) else "")
    if not found:
        raise Unknown("Tailscale is not installed on this computer")
    return found


def local_port(proxy: str) -> str:
    """The port when a page is handed on to this computer itself, "" — it leads elsewhere."""
    where, _, port = proxy.rpartition(":")
    return port if where == "http://127.0.0.1" and re.fullmatch(r"\d{1,5}", port) else ""


def typed(args: str) -> str:
    """The command as the person can paste it: the app puts no `tailscale` in PATH until it is asked to."""
    return f"`tailscale {args}`" if shutil.which("tailscale") else f"`TAILSCALE_BE_CLI=1 {APP} {args}`"


def ask(*args: str) -> dict:
    try:
        # without the variable the program of the app opens its window instead of answering
        got = subprocess.run([program(), *args, "--json"], capture_output=True, text=True, timeout=10, stdin=subprocess.DEVNULL, env={**os.environ, "TAILSCALE_BE_CLI": "1"})
        data = json.loads(got.stdout or "null") if got.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        data = False
    if data is None and got.returncode == 0:
        return {}  # nothing is set up
    if not isinstance(data, dict):
        raise Unknown(f"Tailscale does not answer `tailscale {' '.join(args)}`: is the app running and signed in?")
    return data


def valid(phone) -> bool:
    """What the settings may hold: one exact name and one login."""
    return isinstance(phone, dict) and set(phone) == {"name", "login"} and all(isinstance(v, str) for v in phone.values()) \
        and bool(NAME.fullmatch(phone["name"])) and bool(phone["login"]) and phone["login"].isascii()


def only(headers, name: str) -> str | None:
    """The header, if it came exactly once: of two a proxy and the page could read different ones."""
    got = headers.get_all(name) or []
    return got[0].strip() if len(got) == 1 else None


def proxied(headers) -> bool:
    return any(name.lower().replace("_", "-").startswith(PROXY) for name in headers.keys())


def comes(headers, who: dict | None) -> bool:
    """A request through `tailscale serve`: the one allowed name, https, the owner's login. Funnel, devices with a tag and other people come without that login."""
    return bool(who) and (only(headers, "Host") or "").lower() == who["name"] == (only(headers, "X-Forwarded-Host") or "").lower() \
        and only(headers, "X-Forwarded-Proto") == "https" and (only(headers, "Tailscale-User-Login") or "").lower() == who["login"].lower() \
        and "Tailscale-Funnel-Request" not in headers


def me(status: dict) -> dict:
    """{name, login} of this computer; "" — unknown."""
    own = status.get("Self") or {}
    user = (status.get("User") or {}).get(str(own.get("UserID"))) or {}
    return {"name": str(own.get("DNSName") or "").rstrip(".").lower(), "login": "" if own.get("Tags") else str(user.get("LoginName") or "")}


def about_program(status: dict) -> list[str]:
    if status.get("BackendState") != "Running":
        return ["Tailscale is not connected: open the app and connect"]
    out, own = [], me(status)
    version = re.match(r"(\d+)\.(\d+)\.(\d+)", str(status.get("Version") or ""))
    if not version or tuple(map(int, version.groups())) < OLDEST:
        out.append(f"Tailscale {version[0] if version else 'of an unknown version'} is too old: update it to {'.'.join(map(str, OLDEST))} or newer")
    if not NAME.fullmatch(own["name"]):
        out.append("this computer has no name of the kind <mac>.<tailnet>.ts.net: switch on MagicDNS in the Tailscale console")
    elif own["name"] not in (status.get("CertDomains") or []):
        out.append("https is off: switch on HTTPS Certificates in the Tailscale console, the DNS page")
    if not own["login"] or not own["login"].isascii():
        out.append("this computer is not signed in as a person (it has a tag, or the login is unreadable): the page could not tell who comes")
    return out


def beyond(port: int) -> bool:
    """Somebody answers on this port at the computer's own network address: it listens for others too. No network — nobody can come that way now."""
    import page_settings
    here = page_settings.address()
    try:
        with socket.create_connection((here, port), timeout=2):
            return True
    except OSError:
        return False


def about_funnel(parts: list[dict], port: int) -> list[str]:
    """`funnel reset` would take off every page, so the way out is named for each port: `serve` at a port ends Funnel there."""
    on = sorted({place.rpartition(":")[2] for part in parts for place, yes in (part.get("AllowFunnel") or {}).items() if yes})
    return ["Funnel is on, it publishes to the whole internet: " + ", ".join(typed(f"serve --bg {port}" if at == "443" else f"funnel --https={at} off") for at in on)] if on else []


def about_serve(config: dict, name: str, port: int, also: dict) -> list[str]:
    """What `tailscale serve` gives out: at the top, in windows left open (Foreground) and as services. Beside the page only what the person has declared (`also`), at the same
    address. Every stranger gets its own way off: the person's other pages stay."""
    parts, services = [config, *(config.get("Foreground") or {}).values()], config.get("Services") or {}
    if funnel := about_funnel([*parts, *services.values()], port):
        return funnel
    found, strange, doors = False, [], set()
    for part in parts:
        tcp = part.get("TCP") or {}
        for place, site in (part.get("Web") or {}).items():
            host, _, at = place.lower().rpartition(":")
            secure = (tcp.get(at) or {}).get("HTTPS") is True
            here = host == name and at == "443" and secure
            for path, to in (site.get("Handlers") or {}).items():
                to, short = to or {}, path.rstrip("/") or "/"
                proxy = str(to.get("Proxy") or "").rstrip("/")
                if here and short == "/" and proxy == f"http://127.0.0.1:{port}":
                    found = True
                elif here and short in also and proxy == f"http://127.0.0.1:{also[short]}":
                    doors.add(also[short])
                else:
                    off = typed(f"serve --{'https' if secure else 'http'}={at} --set-path={path} off")
                    own = local_port(proxy) if here and short != "/" else ""
                    strange.append(f"{place}{path} → {proxy or to.get('Path') or to.get('Redirect') or 'a text'}. " + (f"A page of the person's own — on their word `dispatch page --also {short}={own}`; not theirs — {off}" if own else f"Take it off: {off}"))
        strange += [f"port {at} → {to['TCPForward']}. Take it off: {typed(f'serve --tcp={at} off')}" for at, to in tcp.items() if (to or {}).get("TCPForward")]
    strange += [f"the service {service}. Take it off: {typed(f'serve clear {service}')}" for service in services]
    out = [f"`tailscale serve` gives out something nobody has declared: {x}" for x in strange]
    out += [f"the page at port {at}, declared with --also, listens beyond this computer: its program must listen on 127.0.0.1 only" for at in sorted(doors) if beyond(at)]
    return out + ([] if found else [f"Tailscale does not hand the page on yet: {typed(f'serve --bg {port}')}"])


def look(port: int, name: str = "", also: dict | None = None) -> tuple[dict, list[str]]:
    """Who may come and what is in the way; nothing in the way — [] and only then a link may be given."""
    try:
        status = ask("status")
        own, wrong = me(status), about_program(status)
        if name and name != own["name"]:
            wrong.append(f"{name} is not the name of this computer in Tailscale" + (f", it is {own['name']}" if own["name"] else ""))
        elif NAME.fullmatch(own["name"]):
            wrong += about_serve(ask("serve", "status"), own["name"], port, also or {})
    except Unknown as e:
        return {}, [str(e)]
    return own, wrong
