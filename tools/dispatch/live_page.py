"""What the dispatcher's live page shows: what waits for the person, what is being done, what comes next. Read only; page_server.py gives it to the browser.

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
ENGLISH = Path(__file__).resolve().parent / "page_en.json"
URL = re.compile(r"https?://[^\s<>\"«»]+[^\s<>\"«».,;:!?)\]]")


def folder(paths) -> Path:
    """Only for its own user, whoever makes it first."""
    where = paths.state / FOLDER
    if paths.state.is_dir():
        where.mkdir(mode=0o700, exist_ok=True)
    return where


def words(paths) -> dict:
    """{"notes": {<number, run or name>: {title, about, link, advice, answer}}, "next": [...], "next_at": seconds}."""
    data = core.read_json(folder(paths) / "words.json", None)
    data = data if isinstance(data, dict) else {}
    return {"notes": data.get("notes") or {}, "next": data.get("next") or [], "next_at": data.get("next_at")}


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
    out = {"id": str(it["n"]), "n": it["n"], "project": it.get("project") or "", "about": note.get("about", ""),
           "title": note.get("title") or plain(URL.sub("", what)) or plain(what), "link": note.get("link") or (link[0] if link else "")}
    answer = note.get("answer", "go" if it["kind"] == "decide" and it.get("go") else "")  # an empty one of the dispatcher: there is nothing to recommend
    return {**out, "advice": note.get("advice") or ("" if "answer" in note else it.get("go") or ""), **copied(heading(out), answer)}


def heading(item: dict) -> str:
    """How a copied answer names its task: the dispatcher must understand it without the page."""
    return f"{item['n']} · {item['title']}:" if item.get("n") else f"«{item['title']}»:"


def copied(head: str, answer: str) -> dict:
    return {"copy": f"{head} {answer}", "whole": bool(answer)}


def open_questions(paths) -> list[dict]:
    """The open ones; one the lead has already withdrawn in its status is not shown even before the list is compared again."""
    out = []
    for it in core.load_asks(paths)["items"]:
        if it["status"] == "open" and not ((paths.status / f"{it['run']}.md").is_file() and core.read_status(paths, it["run"]).get("needs_owner") != it["raw"]):
            out.append(it)
    return out


def waiting(paths, notes: dict) -> list[dict]:
    asked = [question(it, notes.get(str(it["n"]))) for it in open_questions(paths)]
    free = [{"id": key, "n": None, "project": "", "about": "", "link": "", "advice": "", **note} for key, note in notes.items() if note.get("free")]
    return asked + [{**{k: v for k, v in it.items() if k not in ("answer", "free")}, **copied(heading(it), it.get("answer") or "")} for it in free]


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
        out.append({"id": run["run_id"], "project": run["project"], "title": note.get("title") or run["title"], "about": note.get("about", ""), "since": since, "how": how})
    return out


def view(paths, snap: dict | None, now: float) -> dict:
    said = words(paths)
    return {"at": now, "labels": labels(paths), "waiting": waiting(paths, said["notes"]), "working": working(paths, snap, said["notes"]), "next": said["next"]}
