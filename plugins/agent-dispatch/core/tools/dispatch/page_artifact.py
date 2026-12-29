"""The mode `artifact`: a still copy of the board on claude.ai. Code makes the file and knows when the published page is behind; only the dispatcher can publish.

`<state>/page/artifact.html` is the live page with its data inside: it asks nobody, and its buttons only copy. The link and the secret of the live page are not in it.
`artifact.json`: link, made — the print of what the file shows, out — of what is published, at — when.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import secrets
import time
from pathlib import Path

import dispatch_core as core
import live_page

FILE, NOTE = "artifact.html", "artifact.json"
SITES = ("claude.ai", "www.claude.ai")
QUIET_SEC = 120  # a change settles before the dispatcher is woken for it
APART_SEC = 600  # each update is a turn of the dispatcher: not more often than this
PRICE = "It changes only when the dispatcher publishes it again, each time costs tokens, and the texts of the tasks go to claude.ai"
CODEX = "Codex cannot publish pages on claude.ai, only a dispatcher in Claude Code can. For a phone there is `dispatch page --mode tailscale`"


def ours(link: str) -> bool:
    """A whole https link to a page on claude.ai and nothing around it."""
    site, _, page = link.removeprefix("https://").partition("/")
    return link.startswith("https://") and site in SITES and bool(re.fullmatch(r"[\w./-]+", page))


def nowhere(paths) -> str:
    """Why this dispatcher cannot publish; "" — it can, as far as code can tell."""
    return CODEX if (core.read_dispatcher(paths) or {}).get("program") == "codex" else ""


def stays(link: str) -> str:
    return (f"The published page stays online as it was: {link}. Tell the person: it goes only when it is deleted, by them on claude.ai or by you on their word; "
            "after that `dispatch page --published off`")


def record(paths) -> dict:
    data = core.read_json(live_page.folder(paths) / NOTE, None)
    return {k: v for k, v in (data if isinstance(data, dict) else {}).items() if isinstance(v, (int, float) if k == "at" else str)}


def shown(paths, snap: dict | None, now: float) -> dict:
    """No way back for a closed card: the page cannot tell anybody."""
    return {**live_page.view(paths, snap, now), "closed": []}


def print_of(view: dict) -> str:
    """Changes when the person would read something else: not with the time, nor when an agent pauses and goes on."""
    work = [{**{k: v for k, v in it.items() if k != "how"}, "stopped": it["how"] == "stopped"} for it in view["working"]]
    mac = view["machine"]
    mac = [mac["heat"] if mac["heat"] not in ("normal", "unknown") else "", [w["title"] for w in mac["waits"] + mac["queue"]]]  # not the load and what runs: they change all day
    return hashlib.sha256(json.dumps([view["labels"], view["waiting"], work, view["next"], mac], sort_keys=True).encode()).hexdigest()


def page(view: dict) -> str:
    """The data goes in last and without "<": whatever a text of a task holds, it does not leave its place."""
    text = live_page.PAGE.read_text(encoding="utf-8").replace(' nonce="{{nonce}}"', "").replace("<title>…</title>", f"<title>{html.escape(view['labels']['title'])}</title>")
    return text.replace("{{still}}", json.dumps(view, ensure_ascii=False).replace("<", "\\u003c"))


def make(paths, view: dict) -> Path:
    where = live_page.folder(paths)
    tmp = where / f".artifact.{secrets.token_hex(6)}"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w", encoding="utf-8") as f:
        f.write(page(view))
    tmp.replace(where / FILE)
    core.write_json(where / NOTE, {**record(paths), "made": print_of(view)})
    return where / FILE


def look(sh, paths) -> dict | None:
    try:
        return core.snapshot(sh, paths)
    except core.DispatchError:
        return None


def how(sh, paths) -> list[str]:
    """For `dispatch page` in this mode: a fresh file, and what the dispatcher does with it."""
    if why := nowhere(paths):
        return [f"The copy on claude.ai is not updated any more: {why}"]
    view = shown(paths, look(sh, paths), time.time())
    made, said = make(paths, view), record(paths)
    if said.get("link") and said.get("out") == said["made"]:
        return [f"On the phone, signed in to claude.ai: {said['link']}", f"It is up to date. {PRICE}"]
    where = f"over the page that is there, not a new one: {said['link']}" if said.get("link") else "as a new page: it is private until the person shares it"
    return [f"To publish now, {where}", f"- the file is ready: {made}. Publish it as it is, with the tool for artifacts, never write the page yourself",
            "- after the tool has reported success: `dispatch page --published <link>`; a new page — give the person its link",
            "- no such tool in this chat, or it refuses — tell the person why and go back: `dispatch page --mode local`", PRICE]


def published(paths, settings: dict, link: str) -> list[str]:
    where, said = live_page.folder(paths), record(paths)
    if link == "off":
        for name in (FILE, NOTE):
            (where / name).unlink(missing_ok=True)
        return ["The published page is forgotten" + (". The mode is still artifact: the next one is a new page" if settings["mode"] == "artifact" else "")]
    if settings["mode"] != "artifact":
        raise core.DispatchError(f"--published: the mode is {settings['mode']}, not artifact")
    if not ours(link):
        raise core.DispatchError("--published: the link of the page on claude.ai as the tool gave it, with https, or off when the page is deleted")
    if not said.get("made"):
        raise core.DispatchError("--published: there is no file yet, `dispatch page` makes it")
    core.write_json(where / NOTE, {"link": link, "made": said["made"], "out": said["made"], "at": time.time()})
    old = said.get("link")
    return [f"On the phone, signed in to claude.ai: {link}", *([stays(old).split(";")[0]] if old and old != link else [])]


def behind(paths, snap: dict | None, now: float) -> str:
    """The print of what should be out there; "" — the published page shows it, or there is nothing to publish."""
    import page_settings
    data = page_settings.settings(paths)
    if data["mode"] != "artifact" or not data["on"] or snap is None or nowhere(paths):
        return ""
    fresh = print_of(shown(paths, snap, now))
    return "" if fresh == record(paths).get("out") else fresh


def status(sh, paths) -> list[str]:
    """For `dispatch status`."""
    import page_settings
    if page_settings.settings(paths)["mode"] != "artifact":
        return []
    if why := nowhere(paths):
        return [f"The copy of the page on claude.ai is not updated any more: {why}"]
    if not behind(paths, look(sh, paths), time.time()):
        return []
    return ["The page on claude.ai is out of date: `dispatch page` says how to publish it. Do it last, when the cards and next steps are in order"]


def remind(paths, snap: dict | None, seen: dict, now: float) -> list[str]:
    """For the watcher: once for each state of the page, when it has settled, and not too often."""
    fresh, was = behind(paths, snap, now), seen.get("artifact") if isinstance(seen.get("artifact"), dict) else {}
    if not fresh:
        if was:
            seen["artifact"] = {"at": was.get("at", 0)}
        return []
    if was.get("print") != fresh:
        was = seen["artifact"] = {"print": fresh, "since": now, "at": was.get("at", 0)}
    if was.get("told") or now - was["since"] < QUIET_SEC or now - was["at"] < APART_SEC:
        return []
    was.update(told=True, at=now)
    return ["the page on claude.ai is out of date: `dispatch page`, then publish it"]
