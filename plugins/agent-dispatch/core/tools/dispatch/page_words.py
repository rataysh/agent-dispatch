"""The words on the live page: `dispatch note` (for an item), `dispatch next` (next steps), `dispatch page --json`. The link and the modes — page_mode.py.

The dispatcher writes for a person who does not remember the talk. A recommended answer is tried at once against the rules of consent (policy.py):
one that would open nothing when it comes back is refused here, not after the person has pasted it. So are a card without its reason, a report with a
question inside, words only an agent understands, and a second card about the same thing.
"""
from __future__ import annotations

import copy
import json
import re
import time

import asks
import dispatch_core as core
import live_page
import matters
from page_card import LIMITS, alike, idle, links, moment, one_line, require_new, require_whole
import policy
import replies

NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")
STEPS, STEP = 5, 160
OLD_DAYS = 3  # an item of the dispatcher's own nobody touched for so long is asked about
CLOSED = 20


def change(paths, how) -> None:
    """Under a lock; texts of closed questions and finished runs are dropped on the way."""
    where = live_page.folder(paths)
    with core.file_lock(where / "words.lock", wait=10):
        data = live_page.words(paths)
        how(data)
        alive = {str(it["n"]) for it in live_page.open_questions(paths)} | {r["run_id"] for r in core.load_runs(paths) if core.run_live(paths, r, None) or r.get("state") == "merged"}
        data["notes"] = {k: v for k, v in data["notes"].items() if (v.get("free") and not live_page.gone(v, time.time())) or k in alive}
        data["closed"] = data["closed"][-CLOSED:]
        data["answered"] = [a for a in data["answered"] if a.get("note") or a["key"] in alive]  # a question that is closed has its outcome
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


def press(paths, key: str, back: bool = False) -> bool:
    """The person closes a card on the page, or brings it back. Only an item without a number and not a decision: a press answers no agent and consents to nothing."""
    done = []

    def how(data):
        if back:
            was = next((c for c in reversed(data["closed"]) if c["key"] == key), None)
            if was and key not in data["notes"]:
                data["closed"].remove(was)
                data["notes"][key] = {**{k: v for k, v in was["note"].items() if k != "until" or v > time.time()}, "touched": time.time()}
                done.append(key)
        elif (it := data["notes"].get(key)) and it.get("free") and live_page.kind_of(it) in live_page.PRESSED:
            data["closed"].append({"key": key, "at": time.time(), "note": data["notes"].pop(key)})
            done.append(key)
    change(paths, how)
    return bool(done)


def pressed(paths, seen: dict, now: float) -> list[str]:
    """For the watcher: steps and ratings the person has marked as done, once each and after a minute to change their mind. A report that was read wakes nobody."""
    known, out = seen.setdefault("pressed", []), []
    closed = live_page.words(paths)["closed"]
    known[:] = [at for at in known if any(c["at"] == at for c in closed)]
    for it in closed:
        if it["at"] not in known and now - it["at"] >= 60 and live_page.kind_of(it["note"]) != "read":
            known.append(it["at"])
            out.append(f"the person pressed \"done\" on the page: {it['key']} · {it['note']['title']}")
    return out


def note(paths, key: str, drop: bool = False, separate: bool = False, **given) -> str:
    """Words for a question (its number), a run (its name) or an item of the dispatcher's own (a new short name)."""
    asked = next((it for it in live_page.open_questions(paths, every=True) if str(it["n"]) == key), None)
    run = (paths.runs / f"{key}.json").is_file() if re.fullmatch(r"[\w.-]+", key) else False
    if drop:
        have = live_page.words(paths)
        answered = not asked and any(a["key"] == key for a in have["answered"])
        if key not in have["notes"] and not answered:
            raise core.DispatchError(f"nothing is written for {key}")
        change(paths, lambda data: (data["notes"].pop(key, None), asked or replies.settle(data, key)))
        if answered:
            return f"{key}: the answer has its outcome, the card does not come back"
        return f"{key}: taken off the page" if not (asked or run) else f"{key}: its words are removed, the page shows the agent's own"
    if key.isdigit() and not asked:
        raise core.DispatchError(f"no open question {key}: `dispatch inbox`")
    if not (asked or run or NAME.fullmatch(key)):
        raise core.DispatchError(f"{key[:60]!r}: a question's number, a run's name, or for an item without a number a short name of your own: Latin letters, digits, \"-\"")
    until, kind, link = given.pop("until", None), given.pop("kind", None), given.pop("link", None)
    said = {k: one_line(f"--{k}", v, LIMITS[k]) for k, v in given.items() if v is not None}
    said.update({"kind": kind} if kind else {}, **({"until": moment(until)} if until else {}), **({"links": links(link)} if link is not None else {}))
    if not said and not separate:
        raise core.DispatchError("nothing to write: --kind, --title, --why, --about, --link, --advice, --answer, --until, or --drop")
    if run and set(said) - {"title", "about"}:
        raise core.DispatchError("a run has only --title and --about: what waits for the person is a question or an item of its own")
    now, was = time.time(), live_page.words(paths)["notes"].get(key) or next((a["note"] for a in live_page.words(paths)["answered"] if a["key"] == key and a.get("note")), {})
    new = {**was, **said}
    if new.get("title"):
        new["title"] = live_page.plain(new["title"])
    if not new.get("title"):
        raise core.DispatchError("--title is needed: what it is, in the person's language and plain words")
    if not run:
        if asked:
            new.setdefault("kind", "do" if asked["kind"] == "do" else "decide")
        elif new.get("kind") not in live_page.KINDS:
            raise core.DispatchError("--kind is needed: decide (the person answers), do (their own step), rate (look and judge), read (a report, no answer)")
        else:
            new["free"] = True
            for name, kinds in (("answer", ("do", "rate", "read")), ("advice", ("read",))):  # left from the card's previous kind
                if new["kind"] in kinds and name not in said:
                    new.pop(name, None)
        if separate:
            new["separate"] = True
        require_whole(new, asked)
        card = live_page.question(asked, new) if asked else live_page.own(key, new)
        if not separate and (not was or {"title", "links", "kind"} & set(said)):
            require_new(paths, key, card, now)
        new.update(added=was.get("added") or now, touched=now)
    if asked and new.get("answer"):
        require_consent(paths, asked, new["answer"])
    if asked:
        asks.pass_on(paths, asked["n"])
    change(paths, lambda data: (data["notes"].__setitem__(key, {k: v for k, v in new.items() if v or k == "answer"}), asked or replies.settle(data, key)))  # a card written anew waits again
    if run:
        return f"{key}: on the page"
    near = next((o for o in live_page.waiting(paths, live_page.words(paths)["notes"], now) if o["id"] != key and alike(card, o)), None)
    if near and not new.get("separate"):
        return shown(key, card, asked) + f"\nIs it the same as {near['id']} · {near['title']}? Then take one off; they differ — `dispatch note {key} --separate`"
    return shown(key, card, asked)


def shown(key: str, card: dict, asked: dict | None) -> str:
    if card["press"]:
        return f"{key}: on the page. The person closes it there with a button" + ("" if card["kind"] == "read" else ", and you are woken")
    return f"{key}: on the page. The person copies: {card['copy']}" + ("" if asked else f". It has no number: that answer, pasted with its heading, takes it off; an answer in other words — `dispatch note {key} --drop`")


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


def to_mend(paths, now: float | None = None) -> list[str]:
    """For the dispatcher's status: what on the page the person will not understand, and what may lie there for nothing."""
    now, said = time.time() if now is None else now, live_page.words(paths)
    notes, cards, out = said["notes"], live_page.waiting(paths, said["notes"], now), replies.lines(paths)
    if bare := [it["id"] for it in cards if it["id"] not in notes]:
        out.append(f"The page has no plain words for: {', '.join(bare)} — `dispatch note <number> --title … --why … --about … [--link …] [--answer …]`")
    if poor := [it["id"] for it in cards if it["id"] in notes and not (it["why"] and notes[it["id"]].get("kind"))]:
        out.append(f"Cards that do not say why they are there: {', '.join(poor)} — `dispatch note <number|name> --kind decide|do|rate|read --why …`, or `--drop`")
    if empty := [f"{it['id']} · {it['title']}" for it in cards if idle(it) or it["id"] in notes and it["kind"] in ("decide", "do") and not it["about"]]:
        out.append(f"Under \"Waiting for you\", but no step of the person is named: {'; '.join(empty)} — answered: `dispatch answer`; an agent does it: `dispatch note <card> --in-work <run>`; "
                   "a step is needed: say it in --about")
    out += [f"{it['n']} is answered, but the agent that asked was finished and nobody does it: `dispatch start … --for {it['n']}`, or `dispatch note {it['n']} --in-work <run>`; nothing to do — `dispatch close {it['n']} \"<why>\"`"
            for it in matters.left(paths, now)]
    for it in cards:
        note = notes.get(it["id"]) or {}
        if note.get("until") and note["until"] < now:
            out.append(f"The time of a card is over: {it['id']} · {it['title']} — take it off (`--drop`) or give a new `--until`")
        elif note.get("free") and it["kind"] != "read" and not note.get("until") and now - (note.get("touched") or now) > OLD_DAYS * 86400:
            out.append(f"On the page for more than {OLD_DAYS} days: {it['id']} · {it['title']} — still needed? `--drop`, or `--until <date>`")
    out += [f"Two cards about one thing? {a['id']} · {a['title']} and {b['id']} · {b['title']} — leave one (they differ — `dispatch note {b['id']} --separate`)" for i, a in enumerate(cards) for b in cards[i + 1:]
            if alike(a, b) and not (notes.get(a["id"], {}).get("separate") or notes.get(b["id"], {}).get("separate"))]
    if today := [f"{c['key']} · {c['note']['title']}" for c in said["closed"] if now - c["at"] < 86400]:
        out.append("Closed by the person on the page: " + "; ".join(today))
    own = core.read_json(live_page.folder(paths) / "labels.json", None)
    if isinstance(own, dict) and (left := needed(paths) - set(own)):
        out.append(f"{len(left)} words of the page are not translated yet: `dispatch page --labels` prints all, `--labels <file>` takes the translation")
    return out


def needed(paths) -> set[str]:
    """The words the person sees; those of the still copy only in its mode."""
    import page_settings
    every = set(json.loads(live_page.ENGLISH.read_text(encoding="utf-8")))
    return every if page_settings.settings(paths)["mode"] == "artifact" else {k for k in every if not k.startswith("still")}


# ---------------------------------------------------------------- dispatch page --json


def as_json(sh, paths) -> str:
    """The same data the page shows, for another board of the person. The link and its secret are not in it."""
    try:
        snap = core.snapshot(sh, paths)
    except core.DispatchError:
        snap = None
    return json.dumps(live_page.view(paths, snap, time.time()), ensure_ascii=False, indent=2)
