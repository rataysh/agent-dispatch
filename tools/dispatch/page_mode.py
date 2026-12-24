"""`dispatch page`: which of the three ways the person has their board, and the switch between them.

local — the live page on this computer, from the first start; `--network on` adds a phone in the same home network;
artifact — besides it a still copy on claude.ai (page_artifact.py) that the dispatcher publishes again when it has changed;
tailscale — the live page on the person's phone from anywhere (phone.py). TAILSCALE.md is the way there.
The page on this computer stays in every mode. A switch closes what the mode before had opened; what code cannot close (a published page) is said.
"""
from __future__ import annotations

import http.client
import json
import re
import time
from pathlib import Path

import dispatch_core as core
import live_page
import page_artifact
import page_server
import page_settings
import phone

GUIDE = Path(__file__).resolve().parent / "TAILSCALE.md"
WHAT = {"local": "only this computer", "artifact": "a still copy of the page on claude.ai", "tailscale": "the live page on the person's phone, from anywhere"}
OTHERS = {
    "local": "`dispatch page --mode local`: only this computer, nothing to set up",
    "artifact": f"`dispatch page --mode artifact`: a private page on claude.ai, opens on a phone, nothing to install. {page_artifact.PRICE}",
    "tailscale": f"`dispatch page --mode tailscale`: the live page itself on the phone, no agent in between. Needs Tailscale, set up once with the person: {GUIDE}",
}


def set_labels(paths, file: str) -> None:
    english = json.loads(live_page.ENGLISH.read_text(encoding="utf-8"))
    try:
        data = json.loads(Path(file).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise core.DispatchError(f"--labels {file}: {e}")
    if not isinstance(data, dict) or set(data) != set(english) or any(not isinstance(v, str) or not v.strip() or len(v) > 200 for v in data.values()):
        raise core.DispatchError("--labels: the same keys as `dispatch page --labels` prints, each a short text")
    if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", data["lang"]):
        raise core.DispatchError("--labels: lang is a language code, such as en or de")
    core.write_json(live_page.folder(paths) / "labels.json", data)


def answers(data: dict) -> bool:
    try:
        link = http.client.HTTPConnection("127.0.0.1", data["port"], timeout=2)
        link.request("GET", f"/{data['key']}/")
        return link.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False


def listed(wrong: list[str]) -> str:
    return "\n".join(f"- {x}" for x in wrong)


def on_phone(data: dict) -> list[str]:
    """Checked anew each time: Tailscale's settings change without us. The link is given only when nothing is in the way."""
    own, wrong = phone.look(data["port"], data["phone"]["name"], data.get("also"))
    if not wrong and own != data["phone"]:
        wrong = ["this computer is signed in to Tailscale as somebody else now: `dispatch page --mode tailscale` once more"]
    if wrong:
        return [f"For the phone there is no link now (the way: {GUIDE}):", *listed(wrong).splitlines()]
    return [f"On the phone, from anywhere, with Tailscale on: https://{data['phone']['name']}/{data['key']}/", *(f"Beside it, by a link of its own: https://{data['phone']['name']}{place}/ (port {at})" for place, at in (data.get("also") or {}).items()),
            phone.UNSEEN, "Do not send the link on. A new one: `dispatch page --new-link`"]


def declared(data: dict, said: list[str]) -> dict:
    """--also /notes=8500, --also /notes=off: the person's other local pages at the board's address in Tailscale."""
    known = dict(data.get("also") or {})
    for one in said:
        place, _, port = one.partition("=")
        if port == "off" and known.pop(place, None):
            continue
        new = {place: int(port)} if port.isascii() and port.isdigit() else {}
        if not new or page_settings.neighbours(new, data["port"]) != new:
            raise core.DispatchError(f"--also {one}: a path and the port of another local page, such as /notes=8500 (not the board's own port), or /notes=off for one that is declared")
        known.update(new)
    return {**{k: v for k, v in data.items() if k != "also"}, **({"also": known} if known else {})}


def left(paths, was: dict, now: dict) -> list[str]:
    """What the mode before had opened, and what became of it."""
    if was["mode"] == now["mode"]:
        return []
    if was["mode"] == "tailscale":
        return ["The phone is refused now. Tailscale itself still leads here; the person can take that off too: " + phone.typed("serve --https=443 --set-path=/ off")]
    if was["mode"] == "artifact" and (link := page_artifact.record(paths).get("link")):
        return [page_artifact.stays(link)]
    return ["The home network is refused now"] if was["network"] else []


def command(paths, mode: str | None = None, network: str | None = None, labels: str | None = None, new_link: bool = False, port: int | None = None, power: str | None = None,
            published: str | None = None, also: list[str] | None = None, sh=None, wait: float = 12.0) -> list[str]:
    if labels == "":
        return [live_page.ENGLISH.read_text(encoding="utf-8").rstrip()]
    was = page_settings.settings(paths)
    if published is not None:
        return page_artifact.published(paths, was, published)
    if labels:
        set_labels(paths, labels)
    if port is not None and not 1024 <= port <= 65535:
        raise core.DispatchError("--port: from 1024 to 65535")
    to = mode or was["mode"]
    if network == "on" and to != "local":
        raise core.DispatchError(f"--network is a part of the local mode, and this is {to}: `dispatch page --mode local --network on`")
    data = {**was, "mode": to, "network": network == "on" if network else was["network"] and not mode, **({"port": port} if port else {}), **({"on": power == "on"} if power else {}),
            **({"key": page_settings.secrets.token_urlsafe(32)} if new_link else {})}
    data = declared(data, also or [])
    if to != "tailscale":
        data.pop("phone", None)
    elif mode:
        data["phone"], wrong = phone.look(data["port"], also=data.get("also"))
        if wrong:
            raise core.DispatchError(f"the mode stays {was['mode']}, nothing is changed. In the way:\n{listed(wrong)}\nHow to get there with the person: {GUIDE}")
    if mode == "artifact" and (why := page_artifact.nowhere(paths)):
        raise core.DispatchError(f"the mode stays {was['mode']}, nothing is changed: {why}")
    if data != was:
        page_settings.save(paths, data)
    if not data["on"]:
        return ["The page is off. On again: `dispatch page --on`", *left(paths, was, data)]
    end = time.monotonic() + wait
    while time.monotonic() < end:
        page_server.ensure(paths)
        time.sleep(0.5)
        if (data == was or page_server.serves(paths, data)) and answers(data):  # the previous server may still answer for a second
            break
    else:
        why = live_page.folder(paths) / "trouble.txt"
        raise core.DispatchError("the page did not open: " + (why.read_text(encoding="utf-8").strip() if why.is_file() else "no answer") + ". The port is taken by another program? `dispatch page --port <number>`")
    first, *more = page_settings.links(data)
    out = [f"Mode: {to} — {WHAT[to]}" + (" and a phone in the same home network" if data["network"] else ""), f"The page, on this computer: {first}"]
    if data["network"]:
        out += [*(f"If the phone does not know that name: {x} (this address may change)" for x in more),
                "Whoever has the link sees the page and can take cards off it: do not send it on. A new link instead of this one: `dispatch page --new-link`"]
    if to == "tailscale":
        out += on_phone(data)
    if to == "artifact":
        out += page_artifact.how(sh or core.Shell(), paths)
    return [*out, *left(paths, was, data), "Other modes, on the person's word:", *(f"- {OTHERS[m]}" for m in page_settings.MODES if m != to)]


def greeting(state: Path) -> str:
    """For the appointment: the person learns of the page from the dispatcher's first answer. "" — there is no page."""
    paths = core.Paths(state=state, hub=state / "core")
    if not page_server.wanted(paths):
        return ""
    data = page_settings.settings(paths)
    where = page_settings.links(data)[0] if data["mode"] == "local" else "ask `dispatch page` for its link"
    return (f"The person's board — what waits for them, what is in work, what comes next — is a live page, mode {data['mode']} ({WHAT[data['mode']]}): {where}\n"
            "Give them this link in your first answer, with one line on what it is; for a phone there are other modes, `dispatch page` names them.\n")
