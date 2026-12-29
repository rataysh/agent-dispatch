"""What was asked of the person and which run does it now. A question the person has settled in words, while a new run took it on, used to stay in "Waiting for you":
nothing connected the two, so the dispatcher could only rewrite the card into "nothing is needed from you".

The connection is `matters: [{id, title}]` in the run's record. While that run goes on, the page shows the matter under "In progress" and not among what waits; a question that is still open
comes back when the run is over, so nothing is lost. `dispatch start` in a project with a question of that kind asks which one the run is for.
"""
from __future__ import annotations

import datetime as dt
import os
import time

import dispatch_core as core
import live_page
import replies

NONE = "none"
DAY = 86400


def goes_on(paths, run: dict, snap: dict | None = None) -> bool:
    """The run works, rests, or has asked the person something of its own: that question is the card then."""
    if not core.run_live(paths, run, snap):
        return False
    st = core.read_status(paths, run["run_id"])
    return not core.is_none(st.get("needs_owner")) or core.said_state(st) != "done" or not core.rests(paths, run["run_id"], st)


def of(run: dict) -> list[dict]:
    found = run.get("matters")
    return [m for m in found if isinstance(m, dict) and isinstance(m.get("id"), str) and isinstance(m.get("title"), str)] if isinstance(found, list) else []


def in_work(paths, snap: dict | None = None) -> dict:
    """{matter: run} of the runs that go on."""
    return {m["id"]: run["run_id"] for run in core.load_runs(paths) for m in of(run) if goes_on(paths, run, snap)}


def left(paths, now: float | None = None) -> list[dict]:
    """Answered within a day, but the agent that asked was finished already, and no run was started for it. A rejection is the end of the matter, not such an answer."""
    now, runs = time.time() if now is None else now, core.load_runs(paths)
    taken, rejected = {m["id"] for run in runs for m in of(run)}, {run["run_id"] for run in runs if run.get("rejected")}
    return [it for it in core.load_asks(paths)["items"] if it["status"] == "answered" and it.get("delivered") is False and not it.get("settled") and str(it["n"]) not in taken and it["run"] not in rejected
            and it.get("closed") and now - dt.datetime.fromisoformat(it["closed"]).timestamp() < DAY]


def find(paths, key: str) -> dict:
    said = live_page.words(paths)
    notes = {a["key"]: a["note"] for a in said["answered"] if a.get("note")} | said["notes"]
    it = next((x for x in core.load_asks(paths)["items"] if str(x["n"]) == key and x["status"] in ("open", "answered")), None)
    if it:
        return {"id": key, "title": live_page.question(it, notes.get(key))["title"]}
    if (notes.get(key) or {}).get("free"):
        return {"id": key, "title": notes[key]["title"]}
    raise core.DispatchError(f"{key[:60]!r} is neither a question's number nor a card on the page: `dispatch inbox`")


def chosen(paths, project: str, given: list[str]) -> list[dict]:
    """For `start --for`: what this run is for. The dispatcher must say it when something of that project hangs; an agent's own helpers are not asked."""
    if os.environ.get("UML_ROLE"):
        if given:
            raise core.DispatchError("start --for: the dispatcher does this")
        return []
    if NONE in given:
        if len(given) > 1:
            raise core.DispatchError("--for none: alone, without other matters")
        return []
    if given:
        return [find(paths, key) for key in dict.fromkeys(given)]
    if answered := [a for a in replies.pending(paths) if a.get("note")]:
        listed = "; ".join(f"{a['key']} · {a['title']}" for a in answered)
        raise core.DispatchError(f"the person has just answered: {listed}. Is this run for one of them? Repeat with `--for <name>`. For none of them — `--for none`")
    core.sync_asks(paths)
    busy = in_work(paths)
    hang = [it for it in [*live_page.open_questions(paths), *left(paths)] if it.get("project") == project and str(it["n"]) not in busy]
    if hang:
        listed = "; ".join(f"{it['n']} · {find(paths, str(it['n']))['title']}" for it in hang)
        raise core.DispatchError(f"{project} has matters of the person: {listed}. Is this run for one of them? Repeat with `--for <number>`: its card moves to \"In progress\". For none of them — `--for none`")
    return []


def take(paths, run_id: str, found: list[dict]) -> list[str]:
    """The run does these now. A card without a number goes off the page: no agent waits for it, the run has its title."""
    import page_words
    if not found:
        return []
    ids = {m["id"] for m in found}
    for run in core.load_runs(paths):  # one matter, one run
        if run["run_id"] != run_id and ids & {m["id"] for m in of(run)}:
            with core.edit_run(paths, run["run_id"]) as was:
                was["matters"] = [m for m in of(was) if m["id"] not in ids]
    with core.edit_run(paths, run_id) as run:
        run["matters"] = [*(m for m in of(run) if m["id"] not in ids), *found]
    page_words.change(paths, lambda data: [replies.settle(data, key) for key in ids] + [data["notes"].pop(key) for key in ids if (data["notes"].get(key) or {}).get("free")])
    still = {str(it["n"]) for it in live_page.open_questions(paths)}
    return [f"{m['id']}: under \"In progress\" now, with {run_id}" + (f". The number is still open: if the owner has already decided — `dispatch answer {m['id']} \"<their words>\"`; "
            "otherwise the card comes back when the run is over" if m["id"] in still else "") for m in found]


def move(paths, key: str, run_id: str) -> list[str]:
    """`dispatch note <key> --in-work <run>`: a run that already goes on has taken it."""
    run = core.load_run(paths, run_id)
    if not goes_on(paths, run):
        raise core.DispatchError(f"{run_id} is finished: a matter goes under \"In progress\" only with a run that goes on")
    found = find(paths, key)
    if any(it["n"] == int(key) and it["run"] == run_id for it in live_page.open_questions(paths) if key.isdigit()):
        raise core.DispatchError(f"{run_id} itself asks {key} and waits for the answer: `dispatch answer {key} \"<the owner's words>\"`")
    return take(paths, run_id, [found])


def shown(paths, run: dict) -> list[dict]:
    """What the page writes under the run: its matters and the last question the person has answered to it."""
    asked = [it for it in core.load_asks(paths)["items"] if it["run"] == run["run_id"] and it["status"] == "answered" and it.get("delivered", True)][-1:]
    out = of(run)
    return out + [{"id": str(it["n"]), "title": it.get("seen_as") or live_page.question(it)["title"]} for it in asked if str(it["n"]) not in {m["id"] for m in out}]
