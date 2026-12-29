"""The questions of agents (asks.json): one matter of a run is one number, and who the question is for.

An agent that words its question anew, or walks the person through steps, used to leave a trail of cards: every text got its own number. Now the open
question keeps its number, the texts before it are kept in `history`. Consent is the exception: a question about a merge or a publication never shares a
number with another text, so an old "go" opens nothing the person has not read. For the same reason an answer to a text that has changed since is not passed on.

`for: dispatcher` in the status is a question the person need not see: it wakes the dispatcher and is not on the page. Its answer is never a consent.
"""
from __future__ import annotations

import datetime as dt
import re
import shlex
import time

import dispatch_core as core
import policy
import speech

AGAIN_SEC = 600  # taken back and asked in other words so soon after: still the same matter
WALK_SEC = 1800  # one step of the person after another: they are at it with the agent, the dispatcher is not needed
DISPATCHER = "dispatcher"


def ago(it: dict, *keys: str) -> float:
    """Seconds since the first of these times the record has; a damaged one was long ago."""
    try:
        return time.time() - dt.datetime.fromisoformat(next(it[k] for k in keys if it.get(k))).timestamp()
    except (StopIteration, TypeError, ValueError):
        return float("inf")


def for_dispatcher(it: dict) -> bool:
    """The dispatcher answers it itself; `dispatch note` passes it on to the person."""
    return it.get("for") == DISPATCHER and not it.get("passed")


def addressee(status: dict, what: str) -> str:
    return DISPATCHER if str(status.get("for") or "").strip().lower().startswith(DISPATCHER) or speech.local().to_dispatcher.match(what) else "owner"


def consents(*texts: str) -> bool:
    return any(policy.kinds_of(t) for t in texts)


def same_matter(old: dict | None, raw: str, taken: set[str]) -> bool:
    """May the last question of this run go on under its number with another text? Not when a run was started for it: that run does the matter of before."""
    if not old or old["status"] not in ("open", "withdrawn") or str(old["n"]) in taken:
        return False
    return (old["status"] == "open" or ago(old, "closed") < AGAIN_SEC) and not consents(old["raw"], raw)


def reword(it: dict, raw: str, title: str | None) -> None:
    kind, what, go = core.split_ask(raw)
    walk = it["kind"] == kind == "do" and ago(it, "changed", "opened") < WALK_SEC
    it.setdefault("history", []).append({"raw": it["raw"], "until": core.now_iso(), **({"title": title} if title else {})})
    it.update(kind=kind, what=what, go=go, raw=raw, status="open", changed=core.now_iso(), unread=True)
    for key in ("closed", "passed"):
        it.pop(key, None)
    if not walk:
        it.update(round=len(it["history"]), since=it["changed"], shown=False)


def sync(paths) -> tuple[dict, list[dict]]:
    """Compares asks.json with the statuses; returns (data, just opened ones). A number is never reused for another matter.

    "Withdrawn by the lead" — only when the status was read and its needs_owner is already different; no status file is not a change.
    The same text back again opens under the old number; an answered one does not open until the lead changes needs_owner, and after that it is a new question."""
    import live_page
    import matters
    import page_words
    with core.file_lock(paths.state / "asks.lock"):
        data = core.load_asks(paths)
        runs = {r["run_id"]: r for r in core.load_runs(paths)}
        taken = {m["id"] for r in runs.values() for m in matters.of(r)}
        current, seen = {}, {}
        for rid in runs:  # finished ones too: a question stays until answer or the lead closes it
            if not (paths.status / f"{rid}.md").is_file():
                continue
            seen[rid] = core.read_status(paths, rid)
            need = seen[rid].get("needs_owner")
            if not core.is_none(need):
                current[rid] = need
        last, by_key = {}, {}
        for it in data["items"]:
            last[it["run"]] = it
            by_key[(it["run"], it["raw"])] = it  # the last question with this key
        opened, changed, notes = [], [], live_page.words(paths)["notes"]
        for rid, raw in current.items():
            old, to = by_key.get((rid, raw)), addressee(seen[rid], core.split_ask(raw)[1])
            if old is not None and old["status"] == "answered" and for_dispatcher(old) and to == "owner":
                old["cleared"], old = True, None  # the dispatcher could not decide it: now it is asked of the owner, and that is a new question
            was = None if old is None and not same_matter(last.get(rid), raw, taken) else for_dispatcher(old or last[rid])
            if old is not None and not (old["status"] == "answered" and old.get("cleared")):
                if old["status"] == "withdrawn":  # the lead asks the same again — the old number
                    old["status"] = "open"
                    old.pop("closed", None)
            elif same_matter(last.get(rid), raw, taken):
                old = last[rid]
                reword(old, raw, (notes.get(str(old["n"])) or {}).get("title"))
                changed.append(str(old["n"]))
            else:
                kind, what, go = core.split_ask(raw)
                old = {"n": data["next"], "run": rid, "project": runs[rid]["project"], "kind": kind, "what": what,
                       "go": go, "raw": raw, "status": "open", "opened": core.now_iso()}
                data["next"] += 1
                data["items"].append(old)
                opened.append(old)
            if old["status"] == "open":
                old["for"] = to
                if was is not None and was != for_dispatcher(old):  # another one is to answer: news for the dispatcher, whatever it has seen
                    old.update(moved=old.get("moved", 0) + 1, shown=False)
        for it in data["items"]:
            if it["run"] in seen and current.get(it["run"]) != it["raw"]:
                if it["status"] == "open":
                    it.update(status="withdrawn", closed=core.now_iso())
                elif it["status"] == "answered":
                    it["cleared"] = True  # the lead took the answer in: the same text later is a new question
        core.write_json(paths.asks, data)
        if any(n in notes for n in changed):  # the dispatcher's words were about the text of before
            page_words.change(paths, lambda said: [said["notes"].pop(n, None) for n in changed])
    return data, opened


def event(it: dict) -> tuple[object, str]:
    """(what the watcher remembers it by, how it tells the dispatcher)."""
    who = "question to you, the dispatcher — answer it yourself: " if for_dispatcher(it) else ""
    moved = f"/{it['moved']}" if it.get("moved") else ""
    if not it.get("round"):
        return f"{it['n']}{moved}" if moved else it["n"], (who or "new question: ") + core.ask_line(it)
    return f"{it['n']}@{it['round']}{moved}", f"question {it['n']} has changed: {who}{core.ask_line(it)} (before: {before(it)})"


def before(it: dict) -> str:
    return core.clip(core.split_ask(it["history"][-1]["raw"])[1], 120)


def require_current(it: dict, text: str, titled: bool) -> None:
    """The words answer the text of now. titled — they came with the heading of the card as it is. Refuses once; the caller keeps the record."""
    if titled or not it.get("history"):
        return
    if re.match(rf"\s*{it['n']}\s+·\s", text):
        raise core.DispatchError(f"these words stand under the heading of an earlier text of question {it['n']}. Now it asks: {it['what']}. "
                                 "If they fit it, pass on the words without the heading; otherwise the person answers again")
    if it.get("unread"):
        raise core.DispatchError(f"question {it['n']} has changed since it was shown. Now it asks: {it['what']} (before: {before(it)}). "
                                 "If the words fit it, repeat the command; otherwise the person answers again")


def answer_of_dispatcher(it: dict, text: str) -> str:
    kinds = policy.kinds_of(it["raw"])
    note = f"This is no consent to {core.kind_names(kinds)}: only the owner gives it, ask again with `for: owner`. " if kinds else ""
    return f"The dispatcher's answer to the question \"{it['what']}\": {text.strip()}. {note}Update needs_owner in the status and go on."


def start_line(it: dict) -> str:
    return (f"nobody does it now. A new run for it: `dispatch start --project {shlex.quote(it['project'])} --title \"…\" --task-file <file> --for {it['n']}`; "
            f"nothing to do — `dispatch close {it['n']} \"<why>\"`")


def pass_on(paths, n: int) -> None:
    """The dispatcher has written a card for the person: from now on the question is theirs."""
    with core.file_lock(paths.state / "asks.lock"):
        data = core.load_asks(paths)
        for it in data["items"]:
            if it["n"] == n and for_dispatcher(it):
                it["passed"] = True
                core.write_json(paths.asks, data)


def close(paths, n: int, why: str) -> str:
    """An answered question nobody needs to do anything about any more."""
    if not why.strip():
        raise core.DispatchError("close: say why nothing is left to do")
    core.sync_asks(paths)
    with core.file_lock(paths.state / "asks.lock"):
        data = core.load_asks(paths)
        it = next((x for x in data["items"] if x["n"] == n), None)
        if it is None:
            raise core.DispatchError(f"no question {n}")
        if it["status"] == "open":
            raise core.DispatchError(f"question {n} still waits for an answer: `dispatch answer {n} \"<the owner's words>\"`")
        if it["status"] != "answered":
            raise core.DispatchError(f"question {n} was withdrawn by the lead: nothing hangs on it")
        it["settled"] = {"why": why.strip(), "at": core.now_iso()}
        core.write_json(paths.asks, data)
    return f"{n}: closed, nobody is reminded of it again"
