"""What the dispatcher's live page shows: what waits for the person, what is being done, what comes next. page_server.py gives it to the browser.

What waits is a card of one of four kinds: decide (an answer goes to the chat), do (a step of the person), rate (look at things and judge them), read.
A card says why it is here, what to do and how it goes away. One with no question of an agent behind it is closed by a press on the page (page_words.press).

The facts come from the questions, the runs and the terminals; the words for the person — from the dispatcher (`dispatch note`, `dispatch next`,
page_words.py). No words yet — the page shows what there is. All of it lies in `<state>/page/`.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
from pathlib import Path

import dispatch_core as core

FOLDER = "page"
KINDS = ("decide", "do", "rate", "read")  # the order on the page: what holds the work comes first
PRESSED = ("do", "rate", "read")
READ_DAYS = 7  # nothing waits for a report: unread, it leaves by itself
BACK_SEC = 600  # so long the page offers to bring a closed card back
ENGLISH = Path(__file__).resolve().parent / "page_en.json"
PAGE = ENGLISH.with_name("page.html")
URL = re.compile(r"https?://[^\s<>\"«»]+[^\s<>\"«».,;:!?)\]]")


def folder(paths) -> Path:
    """Only for its own user, whoever makes it first."""
    where = paths.state / FOLDER
    if paths.state.is_dir():
        where.mkdir(mode=0o700, exist_ok=True)
    return where


def words(paths) -> dict:
    """{"notes": {<number, run or name>: {kind, title, why, about, link, advice, answer, until, added, touched, free}}, "next": [...], "next_at": seconds,
    "closed": [{key, at, note}] — by a press on the page}."""
    data = core.read_json(folder(paths) / "words.json", None)
    data = data if isinstance(data, dict) else {}
    notes, steps, closed = (v if isinstance(v := data.get(k), t) else t() for k, t in (("notes", dict), ("next", list), ("closed", list)))
    return {"notes": {k: whole for k, v in notes.items() if (whole := sound(v))}, "next": [x for x in steps if isinstance(x, str)], "next_at": data.get("next_at"),
            "closed": [{**c, "note": whole} for c in closed if isinstance(c, dict) and isinstance(c.get("key"), str) and isinstance(c.get("at"), (int, float)) and (whole := sound(c.get("note")))]}


def sound(note) -> dict | None:
    """A note without its damaged fields; one without a title is nothing to show: a broken file stops neither the page nor the watcher."""
    if not isinstance(note, dict) or not isinstance(note.get("title"), str):
        return None
    return {k: v for k, v in note.items() if isinstance(v, (int, float) if k in ("until", "added", "touched") else bool if k in ("free", "separate") else str)}


def labels(paths) -> dict:
    """The page's own words: English, and over it the person's language."""
    english = json.loads(ENGLISH.read_text(encoding="utf-8"))
    own = core.read_json(folder(paths) / "labels.json", None)
    return {**english, **{k: v for k, v in (own if isinstance(own, dict) else {}).items() if k in english}}


def plain(text: str) -> str:
    """One line, and without the marks that would end the heading of a copied answer."""
    return " ".join(str(text or "").split()).rstrip(" .:;,")


def question(it: dict, note: dict | None = None) -> dict:
    """An open question for the page: the dispatcher's words, otherwise the agent's own."""
    note = note or {}
    what = it["what"].split(" · ")[0]
    link = URL.search(it["what"])
    kind = note["kind"] if note.get("kind") in KINDS and note["kind"] != "read" else "do" if it["kind"] == "do" else "decide"
    out = {"id": str(it["n"]), "n": it["n"], "project": it.get("project") or "", **looks(note, kind), "press": False,
           "title": note.get("title") or plain(URL.sub("", what)) or plain(what), "link": note.get("link") or (link[0] if link else "")}
    answer = note.get("answer", "go" if it["kind"] == "decide" and it.get("go") else "")  # an empty one of the dispatcher: there is nothing to recommend
    return {**out, "advice": note.get("advice") or ("" if "answer" in note else it.get("go") or ""), **copied(heading(out), answer)}


def looks(note: dict, kind: str) -> dict:
    return {"kind": kind, "why": note.get("why", ""), "about": note.get("about", ""), "added": note.get("added"), "until": note.get("until")}


def kind_of(note: dict) -> str:
    """Of an item without a number. Written before there were kinds: with a ready answer it may be a decision, and that is never closed by a press."""
    return note["kind"] if note.get("kind") in KINDS else "decide" if note.get("answer") else "do"


def gone(note: dict, now: float) -> bool:
    """A report nobody read in time."""
    return bool(note.get("free")) and kind_of(note) == "read" and now > min(note.get("until") or float("inf"), (note.get("touched") or now) + READ_DAYS * 86400)


def heading(item: dict) -> str:
    """How a copied answer names its task: the dispatcher must understand it without the page."""
    end = "" if item["title"].endswith(("?", "!")) else ":"
    return f"{item['n']} · {item['title']}{end}" if item.get("n") else f"«{item['title']}»{end}"


def copied(head: str, answer: str) -> dict:
    return {"copy": f"{head} {answer}", "whole": bool(answer)}


def open_questions(paths) -> list[dict]:
    """The open ones; one the lead has already withdrawn in its status is not shown even before the list is compared again."""
    out = []
    for it in core.load_asks(paths)["items"]:
        if it["status"] == "open" and not ((paths.status / f"{it['run']}.md").is_file() and core.read_status(paths, it["run"]).get("needs_owner") != it["raw"]):
            out.append(it)
    return out


def own(key: str, note: dict) -> dict:
    """An item of the dispatcher, no agent waits for it."""
    kind = kind_of(note)
    return {"id": key, "n": None, "project": "", **looks(note, kind), "title": note["title"], "link": note.get("link", ""), "advice": note.get("advice", ""),
            "press": kind in PRESSED, **copied(heading(note), note.get("answer") or "")}


def waiting(paths, notes: dict, now: float, snap: dict | None = None) -> list[dict]:
    """Only what needs the person: a matter some run already does is under "In work" (matters.py)."""
    import matters
    busy = matters.in_work(paths, snap)
    cards = [question(it, notes.get(str(it["n"]))) for it in open_questions(paths) if str(it["n"]) not in busy]
    cards += [own(key, note) for key, note in notes.items() if note.get("free") and not gone(note, now)]
    return sorted(cards, key=lambda it: KINDS.index(it["kind"]))


def without_heading(paths, text: str, run: str | None = None, n: int | None = None) -> tuple[str, str]:
    """(the person's own words, the title they saw) of a pasted answer. Only a heading the page itself wrote for an open question is cut off, letter for
    letter: the rest is judged as ever, and anything else before the answer stays in it."""
    said, notes = " ".join(text.split()), words(paths)["notes"]
    for it in open_questions(paths):
        if (n is None or it["n"] == n) and (run is None or it["run"] == run):
            item = question(it, notes.get(str(it["n"])))
            head = heading(item)
            if said.startswith(head) and said[len(head):].strip():
                return said[len(head):].strip(), item["title"]
    return text, ""


def working(paths, snap: dict | None, notes: dict) -> list[dict]:
    """The live runs. A run that is finished or has nothing left but the person's answer is not work."""
    import matters
    out = []
    for run in core.load_runs(paths):
        if run.get("role") == "worker" or not core.run_live(paths, run, snap):
            continue
        st, note = core.read_status(paths, run["run_id"]), notes.get(run["run_id"]) or {}
        said, rests = core.said_state(st), core.rests(paths, run["run_id"], st)
        if rests and (said == "done" or said != "active" and not core.is_none(st.get("needs_owner"))):
            continue
        agent = core.settled_state(paths, run, snap)[0] if snap else "?"
        how = "unknown" if snap is None else "rests" if rests and said == "idle" and agent != "no terminal" else "works" if agent in ("working", "started") else "stopped"
        since = None
        with contextlib.suppress(ValueError, TypeError):
            since = dt.datetime.fromisoformat(run.get("started")).timestamp()
        out.append({"id": run["run_id"], "project": run["project"], "title": note.get("title") or run["title"], "about": note.get("about", ""), "since": since, "how": how,
                    "matters": matters.shown(paths, run)})
    return out


def view(paths, snap: dict | None, now: float) -> dict:
    said = words(paths)
    return {"at": now, "labels": labels(paths), "waiting": waiting(paths, said["notes"], now, snap), "working": working(paths, snap, said["notes"]), "next": said["next"],
            "closed": [{"id": c["key"], "title": c["note"]["title"]} for c in said["closed"] if now - c["at"] < BACK_SEC and c["key"] not in said["notes"]]}
