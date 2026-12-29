"""The person's answers to cards, taken from their message by code. The page copies an answer with its heading, «title»: or "7 · title:"; the hook card-answer.py
gives every message of the dispatcher's chat here.

A card without a number used to stay in "Waiting for you" until the dispatcher remembered to take it off. Now such an answer takes it off at once and is kept, in the
person's words, under `answered` in words.json until the dispatcher says what came of it: `start … --for`, `note … --in-work`, `--drop`, or `--back` when it was no answer.
A question with a number stays open, an agent waits for it: only `dispatch answer` passes the words on, a consent among them. The turn is over and there is no
outcome — the watcher wakes the dispatcher.
"""
from __future__ import annotations

import re
import time

import dispatch_core as core
import live_page

BEFORE = r"[\s.,;:!?·•*\u200b\ufeff–—-]*(?:\d{1,2}[.)]\s+)?"  # what may stand before a heading: a stray dot, a mark of a list. A quotation mark or ">" is a quotation
PASTED = re.compile(r"</?pasted_content\b[^>]*>")
NOT_A_PERSON = re.compile(r"\s*<(?:agent-message|teammate-message|cross-session-message|task-notification)\b")
NO_TURN = 600  # nobody told that the turn is over (Codex, a turn the person broke off): then so many seconds after the answer
AGAIN = 3600
OUTCOME = "`dispatch start … --for {0}` or `dispatch note {0} --in-work <run>`; all done or a no — `dispatch note {0} --drop`; it was no answer — `dispatch note {0} --back`"


def pattern(heading: str) -> str:
    """The heading letter for letter; only the spaces may differ."""
    return (r"(?<!\d)" if heading[0].isdigit() else "") + r"\s+".join(re.escape(part) for part in heading.split())


def found(text: str, headings: dict[str, str]) -> list[tuple[str, str]]:
    """[(card, the person's words)]. A heading counts at the start of a line, or on a line where one already stands: answers pasted one after another. In the middle of
    a sentence it is talk about the card; with nothing after it, it is no answer yet."""
    text, hits = PASTED.sub("\n", text), []
    if NOT_A_PERSON.match(text):
        return []
    spots = sorted(((m.start(), -m.end(), key) for key, head in headings.items() for m in re.finditer(pattern(head), text)))
    end = line = -1  # `line` — the start of the line with the last heading taken
    for start, stop, key in spots:
        begins = text.rfind("\n", 0, start) + 1
        clean = re.fullmatch(BEFORE, text[begins:start])
        if start >= end and (clean or begins == line):
            hits.append((key, begins if clean else start, -stop))
            end, line = -stop, begins
    out = {}
    for (key, _, after), until in zip(hits, [h[1] for h in hits[1:]] + [len(text)]):
        if said := text[after:until].strip(" \t\r\n:"):
            out[key] = f"{out[key]}\n{said}" if key in out else said
    return list(out.items())


def take(paths, text: str, now: float | None = None) -> list[dict]:
    """Records the answers of one message; a card without a number leaves the page. [{key, title, words, n}]"""
    import page_words
    now, out = time.time() if now is None else now, []

    def how(data):
        cards = {key: live_page.own(key, note) for key, note in [*((a["key"], a["note"]) for a in data["answered"] if a.get("note")), *data["notes"].items()] if note.get("free")}
        cards.update({str(it["n"]): live_page.question(it, data["notes"].get(str(it["n"]))) for it in live_page.open_questions(paths)})
        for key, said in found(text, {key: live_page.heading(card) for key, card in cards.items()}):
            was = next((a for a in data["answered"] if a["key"] == key), {})
            note = None if cards[key]["n"] else data["notes"].pop(key, None) or was.get("note")
            data["answered"] = [a for a in data["answered"] if a["key"] != key]
            data["answered"].append({"key": key, "at": now, "title": cards[key]["title"], "words": "\n".join(x for x in (was.get("words"), said) if x), **({"note": note} if note else {})})
            out.append({"key": key, "title": cards[key]["title"], "words": said, "n": cards[key]["n"]})
    core.sync_asks(paths)
    said = live_page.words(paths)
    if said["notes"] or said["answered"] or live_page.open_questions(paths):  # an ordinary message writes nothing
        page_words.change(paths, how)
    return out


def pending(paths) -> list[dict]:
    """Answers without an outcome. A question's own is known without a word of the dispatcher: it is closed, or some run does it."""
    import matters
    answered = live_page.words(paths)["answered"]
    if not any(a["key"].isdigit() for a in answered):
        return answered
    still = {str(it["n"]) for it in live_page.open_questions(paths)} - set(matters.in_work(paths))
    return [a for a in answered if not a["key"].isdigit() or a["key"] in still]


def settle(data: dict, key: str) -> dict:
    """The dispatcher has said what came of it: the answer leaves the list. Its card, {} — there was none."""
    was = next((a for a in data["answered"] if a["key"] == key), {})
    data["answered"] = [a for a in data["answered"] if a["key"] != key]
    return was.get("note") or {}


def back(paths, key: str) -> str:
    """The person only spoke about the card: it waits for them again."""
    import page_words
    was = next((a for a in live_page.words(paths)["answered"] if a["key"] == key), None)
    if not was:
        raise core.DispatchError(f"no answer to {key[:60]!r} is kept: `dispatch status` names those that are")

    def how(data):
        note = settle(data, key)
        if note:
            data["notes"].setdefault(key, {**note, "touched": time.time()})
    page_words.change(paths, how)
    return f"{key}: waits for the person again · {was['title']}"


def outcome(it: dict) -> str:
    return f"`dispatch answer {it['key']} \"<their words>\"`; it was no answer — `dispatch note {it['key']} --back`" if it["key"].isdigit() else OUTCOME.format(it["key"])


def lines(paths) -> list[str]:
    """For status and inbox, with the words: the dispatcher may not remember them."""
    return [f"The person has answered {a['key']} · {a['title']}: \"{core.clip(a['words'], 400)}\". No outcome yet: {outcome(a)}" for a in pending(paths)]


def told(taken: list[dict]) -> str:
    """For the dispatcher, beside the message itself."""
    rows = [f"- {it['key']} · {it['title']}: " + ("" if it["n"] else "off the page now. ") + outcome(it) for it in taken]
    return "This message answers cards of the page. Do what is said, and give each its outcome in this same turn, otherwise you are woken for it:\n" + "\n".join(rows)


def turn_over(paths, now: float) -> None:
    core.write_json(live_page.folder(paths) / "turn.json", {"over": now})


def remind(paths, seen: dict, now: float) -> list[str]:
    """For the watcher: an answer the dispatcher has ended its turn without settling; again every hour."""
    import starts
    queued = starts.matters(paths)  # its outcome is there, it only waits for the computer
    known, waits = seen.setdefault("answered", {}), [a for a in pending(paths) if a["key"] not in queued]
    over = (core.read_json(live_page.folder(paths) / "turn.json", None) or {}).get("over") or 0
    late = [a for a in waits if (over > a["at"] or now - a["at"] >= NO_TURN) and not (known.get(a["key"], [0, 0])[0] == a["at"] and now - known[a["key"]][1] < AGAIN)]
    seen["answered"] = {a["key"]: known[a["key"]] for a in waits if a["key"] in known} | {a["key"]: [a["at"], now] for a in late}
    return [f"the person's answer to the card {a['key']} has no outcome — {a['title']}: {outcome(a)}" for a in late]
