"""The commands behind the live page: `dispatch page` (the link, the network, the language), `dispatch note` (words for an item), `dispatch next` (next steps).

The dispatcher writes for a person who does not remember the talk. A recommended answer is tried at once against the rules of consent (policy.py):
one that would open nothing when it comes back is refused here, not after the person has pasted it.
"""
from __future__ import annotations

import copy
import http.client
import json
import re
import time
from pathlib import Path

import dispatch_core as core
import live_page
import page_server
import policy

NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")
LIMITS = {"title": 90, "about": 320, "link": 500, "advice": 200, "answer": 300}
STEPS, STEP = 5, 160


def one_line(name: str, text: str, most: int) -> str:
    text = " ".join(text.split())
    if len(text) > most:
        raise core.DispatchError(f"{name}: {len(text)} characters, {most} at most — the person reads it on a phone")
    return text


def change(paths, how) -> None:
    """Under a lock; texts of closed questions and finished runs are dropped on the way."""
    where = live_page.folder(paths)
    with core.file_lock(where / "words.lock", wait=10):
        data = live_page.words(paths)
        how(data)
        alive = {str(it["n"]) for it in live_page.open_questions(paths)} | {r["run_id"] for r in core.load_runs(paths) if core.run_live(paths, r, None) or r.get("state") == "merged"}
        data["notes"] = {k: v for k, v in data["notes"].items() if v.get("free") or k in alive}
        core.write_json(where / "words.json", data)


def require_consent(paths, it: dict, answer: str) -> None:
    """The answer the person will paste really opens what the question asks for."""
    run = core.read_json(paths.runs / f"{it['run']}.json", None)
    if not isinstance(run, dict):
        return
    trial = copy.deepcopy(run)
    refused = policy.no_consent(it, answer, policy.approve_from_answer(trial, it, answer, core.run_kind(paths, run)))
    if refused:
        raise core.DispatchError(f"--answer \"{answer}\" would give no consent to {core.kind_names(refused[0])}: {refused[1]}. Word it so that it does — short, a plain yes first, the place named "
                                 "(\"yes, publish to <place>\"); if it is not meant as a yes, begin it with a no")


def note(paths, key: str, drop: bool = False, **given) -> str:
    """Words for a question (its number), a run (its name) or an item of the dispatcher's own (a new short name)."""
    asked = next((it for it in live_page.open_questions(paths) if str(it["n"]) == key), None)
    run = (paths.runs / f"{key}.json").is_file() if re.fullmatch(r"[\w.-]+", key) else False
    if drop:
        if key not in live_page.words(paths)["notes"]:
            raise core.DispatchError(f"nothing is written for {key}")
        change(paths, lambda data: data["notes"].pop(key, None))
        return f"{key}: taken off the page" if not (asked or run) else f"{key}: its words are removed, the page shows the agent's own"
    if key.isdigit() and not asked:
        raise core.DispatchError(f"no open question {key}: `dispatch inbox`")
    if not (asked or run or NAME.fullmatch(key)):
        raise core.DispatchError(f"{key[:60]!r}: a question's number, a run's name, or for an item without a number a short name of your own: Latin letters, digits, \"-\"")
    said = {k: one_line(f"--{k}", v, LIMITS[k]) for k, v in given.items() if v is not None}
    if not said:
        raise core.DispatchError("nothing to write: --title, --about, --link, --advice, --answer, or --drop")
    if run and set(said) - {"title", "about"}:
        raise core.DispatchError("a run has only --title and --about: what waits for the person is a question or an item of its own")
    new = {**(live_page.words(paths)["notes"].get(key) or {}), **said}
    if new.get("title"):
        new["title"] = live_page.plain(new["title"])
    if not new.get("title"):
        raise core.DispatchError("--title is needed: what it is, in the person's language and plain words")
    if new.get("link") and not live_page.URL.fullmatch(new["link"]):
        raise core.DispatchError("--link: a whole address, http:// or https://")
    if asked and new.get("answer"):
        require_consent(paths, asked, new["answer"])
    if not (asked or run):
        new["free"] = True
    change(paths, lambda data: data["notes"].__setitem__(key, {k: v for k, v in new.items() if v or k == "answer"}))
    if run:
        return f"{key}: on the page"
    it = live_page.question(asked, new) if asked else {"copy": f"{live_page.heading(new)} {new.get('answer', '')}"}
    return f"{key}: on the page. The person copies: {it['copy']}"


def steps(paths, texts: list[str], clear: bool = False) -> str:
    if not texts and not clear:
        return "\n".join(f"{i}. {x}" for i, x in enumerate(live_page.words(paths)["next"], 1)) or "No next steps are written."
    if len(texts) > STEPS:
        raise core.DispatchError(f"{len(texts)} steps: {STEPS} at most, the nearest ones")
    new = [one_line(f"step {i}", x, STEP) for i, x in enumerate(texts, 1)]
    if not all(new):
        raise core.DispatchError("an empty step")
    change(paths, lambda data: data.update(next=new, next_at=time.time()))
    return f"next steps on the page: {len(new)}"


def unwritten(paths) -> list[str]:
    """For the dispatcher's status: what the person sees in an agent's words."""
    notes = live_page.words(paths)["notes"]
    bare = [str(it["n"]) for it in live_page.open_questions(paths) if str(it["n"]) not in notes]
    return [f"The page has no plain words for: {', '.join(bare)} — `dispatch note <number> --title … --about … [--link …] [--answer …]`"] if bare else []


# ---------------------------------------------------------------- dispatch page


def as_json(sh, paths) -> str:
    """The same data the page shows, for another board of the person. The link and its secret are not in it."""
    try:
        snap = core.snapshot(sh)
    except core.DispatchError:
        snap = None
    return json.dumps(live_page.view(paths, snap, time.time()), ensure_ascii=False, indent=2)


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


def command(paths, network: str | None = None, labels: str | None = None, new_link: bool = False, port: int | None = None, power: str | None = None, wait: float = 12.0) -> list[str]:
    if labels == "":
        return [live_page.ENGLISH.read_text(encoding="utf-8").rstrip()]
    was = page_server.settings(paths)
    if labels:
        set_labels(paths, labels)
    if port is not None and not 1024 <= port <= 65535:
        raise core.DispatchError("--port: from 1024 to 65535")
    data = {**was, **({"network": network == "on"} if network else {}), **({"port": port} if port else {}), **({"on": power == "on"} if power else {}),
            **({"key": page_server.secrets.token_urlsafe(32)} if new_link else {})}
    if data != was:
        page_server.save(paths, data)
    if not data["on"]:
        return ["The page is off. On again: `dispatch page --on`"]
    end = time.monotonic() + wait
    while time.monotonic() < end:
        page_server.ensure(paths)
        time.sleep(0.5)
        if (data == was or page_server.serves(paths, data)) and answers(data):  # the previous server may still answer for a second
            break
    else:
        why = live_page.folder(paths) / "trouble.txt"
        raise core.DispatchError("the page did not open: " + (why.read_text(encoding="utf-8").strip() if why.is_file() else "no answer") + ". The port is taken by another program? `dispatch page --port <number>`")
    first, *more = page_server.links(data)
    if not data["network"]:
        return [f"The page, only on this computer: {first}", "On a phone in the same home network: `dispatch page --network on`"]
    return [f"The page, also for a phone in the same network: {first}", *(f"If the phone does not know that name: {x} (this address may change)" for x in more),
            "Whoever has the link sees the page: do not send it on. A new link instead of this one: `dispatch page --new-link`"]
