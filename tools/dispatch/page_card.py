"""What a card of the live page must be: whole, in words the person understands, and not the second about one thing. The command is `dispatch note` (page_words.py)."""
from __future__ import annotations

import datetime as dt
import re

import dispatch_core as core
import live_page
import speech

LIMITS = {"title": 90, "why": 200, "about": 320, "link": 500, "link name": 40, "advice": 200, "answer": 300}
LINKS = 8
FOR_AGENTS = re.compile(r"`|\b[a-z][\w-]*-\d{4}-\d{6}\b|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{9,40}\b|(?<!\S)(?:~|/Users|/home|/tmp|/private)/")


def one_line(name: str, text: str, most: int) -> str:
    text = " ".join(text.split())
    if len(text) > most:
        raise core.DispatchError(f"{name}: {len(text)} characters, {most} at most — the person reads it on a phone")
    if name not in ("--link", "--answer", "--about") and (odd := FOR_AGENTS.search(live_page.URL.sub("", text))):  # in --about a command may be the very step
        raise core.DispatchError(f"{name}: \"{odd[0].strip()}\" says nothing to the person: no names of runs, codes of commits, commands or full paths (a command the person is to run goes into --about)")
    return text


def links(given: str | list[str]) -> list[dict]:
    """--link "<name> <address>", as many as there are things to open; a name may be left out only when there is one. An empty one takes the links off."""
    out = []
    for text in [given] if isinstance(given, str) else given:
        name, _, url = " ".join(text.split()).rpartition(" ")
        if not url:
            continue
        if live_page.addresses(url) != [url]:
            raise core.DispatchError("--link: a whole address, http:// or https:// and before it, if you like, a short name: --link \"Snake https://game.example/\"")
        out.append({"name": one_line("--link, the name", name.rstrip(" :-–—"), LIMITS["link name"]), "url": one_line("--link", url, LIMITS["link"])})
    if len(out) > LINKS:
        raise core.DispatchError(f"--link: {len(out)} links, {LINKS} at most — more belong on a page of their own")
    if len(out) > 1 and not all(it["name"] for it in out):
        raise core.DispatchError("--link: several links, and one has no name: the person must see which is which, --link \"Snake https://game.example/\" --link \"Tetris https://game.example/\"")
    for part in ("name", "url"):
        if len({it[part] for it in out}) < len(out):
            raise core.DispatchError(f"--link: two links with the same {'name' if part == 'name' else 'address'}")
    return out


def moment(text: str) -> float:
    try:
        at = dt.datetime.fromisoformat(text.strip())
    except ValueError:
        raise core.DispatchError("--until: 2026-12-31 or \"2026-12-31 18:00\"")
    return (at if ":" in text else at + dt.timedelta(days=1)).timestamp()


def said_in(card: dict) -> set[str]:
    return set(re.findall(r"\w+", card["title"].lower()))


def same(one: dict, two: dict) -> bool:
    """Surely one thing: one report or one page to rate, or a title with all the words of the other."""
    where = [{x["url"].partition("#")[0].rstrip("/") for x in it["links"]} for it in (one, two)]
    if where[0] and where[0] == where[1] and {one["kind"], two["kind"]} <= {"read", "rate"}:
        return True
    a, b = said_in(one), said_in(two)
    return min(len(a), len(b)) >= 3 and (a <= b or b <= a) or bool(a) and a == b


def alike(one: dict, two: dict) -> bool:
    """Maybe one thing: a person sees it at once, a rule does not, so the dispatcher is asked and not refused."""
    a, b = said_in(one), said_in(two)
    return same(one, two) or min(len(a), len(b)) >= 3 and len(a & b) >= 0.6 * min(len(a), len(b))


def idle(card: dict) -> str:
    """The words by which a card says that nothing is needed from the person, "" — it does not say so.

    `idle` — such words; `idle_besides` — "nothing else": a step is named, and nothing besides it; `idle_branch` — what happens after a yes or a no.
    English is built in, another language is in the workshop's own words (speech.py); without them only `matters` holds such a card."""
    if card["kind"] == "read":
        return ""  # a report needs no answer
    said = speech.local()
    for name in ("title", "why", "about", "advice"):
        text = card.get(name) or ""
        for part in re.split(r"(?<=[.!?;])\s+", text):
            found = m[0] if (m := said.idle.search(part)) else ""
            if found and not said.idle_branch.search(part) and not (said.idle_besides.search(part) and len(text) - len(found) > 20):
                return found
    return ""


def require_whole(new: dict, asked: dict | None) -> None:
    """The person understands the card without remembering the talk, and it asks one thing of them."""
    kind = new["kind"]
    if not new.get("why"):
        raise core.DispatchError("--why is needed: why this card is here, what it gives the person, for one who does not remember the talk")
    if kind in ("decide", "do") and not new.get("about"):
        raise core.DispatchError("--about is needed: " + ("what happens after a yes, and after a no" if kind == "decide" else "what exactly to do, step by step"))
    if found := idle(new):
        raise core.DispatchError(f"\"{found}\": then it does not wait for the person. Answered already — `dispatch answer <number> \"<their words>\"`; an agent does it — "
                                 "`dispatch note <card> --in-work <run>`; it will be needed later — drop the card and put a new one, with the step, when its time comes")
    if kind in ("read", "rate") and not new.get("links"):
        raise core.DispatchError(f"--link is needed: where is what the person is to {kind}")
    if asked and kind == "read":
        raise core.DispatchError("an agent waits for an answer to this number, and a report needs none: answer the agent yourself (`dispatch answer` or `send`), "
                                 "and put the report as an item of its own, --kind read")
    if kind == "read" and (new.get("answer") or new.get("advice")):
        raise core.DispatchError("a report is only read: no --answer and no --advice. A decision from it is another card, --kind decide, understandable without the report")
    if not asked and kind != "decide" and new.get("answer"):
        raise core.DispatchError(f"--answer: a card \"{kind}\" without a number is closed by a button on the page, nothing is copied")
    if not asked and kind == "decide" and "answer" not in new:
        raise core.DispatchError("--answer is needed: the ready answer the person copies, or \"\" when you have nothing to recommend")


def require_new(paths, key: str, card: dict, now: float) -> None:
    """Not a second card about the same thing, and not a report the person has already closed."""
    said = live_page.words(paths)
    for other in live_page.waiting(paths, said["notes"], now):
        if other["id"] != key and same(card, other):
            raise core.DispatchError(f"the page already has this: {other['id']} · {other['title']}. Change that card (`dispatch note {other['id']} …`) or take it off first (`--drop`); "
                                     "really another thing — a title that shows the difference and --separate")
    for was in said["closed"]:
        if card["kind"] == "read" and live_page.kind_of(was["note"]) == "read" and same(card, live_page.own(was["key"], was["note"])):
            raise core.DispatchError(f"the person has already read and closed this: {was['note']['title']}. Something new in it — say so in the title, with --separate")
