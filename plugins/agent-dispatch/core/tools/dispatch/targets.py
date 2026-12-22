"""Where to publish: exact places from the owner's words or a lead's question.

Which places exist and what words name them is in the projects' descriptions (places.py); the hook publish-guard reads the same ones. Here are
the general rules of speech. Only a place something is sent to counts ("to the site", "into beta", "update the site"), not every mention.
A negation, condition, delay, question, "or", a second place not joined by "and" and a family without an exact place ("to the store" with no
track) give no consent: a mistake this way costs one command `dispatch approve … --to`, the other way — an unwanted publication.
A place of a family is stricter: every word of the phrase must be known (plain); any unknown one means "not clear".
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from places import Book, current, use  # noqa: E402,F401
from speech import QUOTED, VERSION  # noqa: E402

NAME = re.compile(r"(?<=[\w,:—-] )[^\W\d_][\w-]*")  # a project's name: capitalised, not at the start of a sentence


class Found(NamedTuple):
    targets: list[str]  # exact places; empty — no consent
    unclear: bool       # a place is named, but it is not clear which one
    heard: list[str]    # places that sound like a request, also before the plain check
    denied: list[str]   # excluded or put off: "not to production", "production later"


def _is_where(book: Book, name: str, word: str) -> bool:
    """"0.4.1 is in production" says where something is, not where to send it."""
    where = book.flag(name, "where")
    return bool(where and re.search(where, word, re.I))


def _directed(book: Book, name: str, m: re.Match, before: str) -> bool:
    """The place is named as a goal: "to the site", "update the site", "the site can be published", "to the store: beta"."""
    if m.lastgroup != "exact" and book.speech.compound.match(m.string, m.end()):
        return False  # "update the site footer": a part of it, not the place
    family = book.family(name)
    sure = book.flag(name, "sure")
    return bool(m.lastgroup == "exact" or (sure and re.fullmatch(sure, m.group(), re.I)) or book.speech.towards.search(before)
                or (book.flag(name, "do_after") and book.speech.do_after.match(m.string, m.end()))
                or ((name in book.families or book.flag(name, "object")) and book.speech.updates.search(before))
                or (family and re.search(rf"(?<!\w)(?:{book.families[family]['within']})\W*$", before, re.I)))


def _clauses(said, text: str):
    """(start, end, negation, is it in this part) of the parts of a phrase; a negation reaches past a comma until a new action is named."""
    start, carry = 0, False
    ends = [(m.start(), m.end(), bool(m.group("hard"))) for m in said.breaks.finditer(text)] + [(len(text), len(text), True)]
    for stop, after, hard in ends:
        part = text[start:stop]
        own = bool(said.negation.search(part)) or text[stop:after] == "?"
        negative = own or (carry and not said.action.search(part))
        yield start, stop, negative, own
        start, carry = after, negative and not hard


def plain(text: str) -> bool:
    """The phrase has no unknown words: "to production in January", "prepare a release to production" are not plain requests."""
    book = current()
    text = book.sub(lambda m: m.group() if book.flag(book.name_of(m), "thing") else " ", QUOTED.sub(" ", text or ""))
    text = NAME.sub(lambda m: " " if m.group()[0].isupper() and not book.speech.negation.fullmatch(m.group()) else m.group(), VERSION.sub(" ", text))
    return bool(book.speech.plain.fullmatch(text))


def find(text: str, names: str = "") -> Found:
    """names — text whose names the phrase may use: the question, the run's title (speech.Speech.readable)."""
    book = current()
    said = book.speech
    text = said.not_a_ban.sub("", text or "")
    whole = text
    text = QUOTED.sub(lambda m: " " * len(m.group()), text)  # "update the site" in quotes is the name of a button, not a request
    text = said.merge_of.sub("merge", text)
    good, denied, other, last, unclear = [], [], set(), None, False
    for start, stop, negative, own in _clauses(said, text):
        if said.hold.search(text[start:stop]) and not book.search(text, start, stop):
            unclear = True
        for m in book.finditer(text, start, stop):
            name, before = book.name_of(m), text[:m.start()]
            if _is_where(book, name, m.group()) or said.elsewhere.search(before):
                continue
            if negative:
                if own:
                    denied.append(name)
                continue
            gap = text[last:m.start()] if last is not None else ""
            also = last is not None and said.also.fullmatch(gap)
            alone = said.filler.fullmatch(text[start:m.start()]) and not text[m.end():stop].strip()
            if not (alone or also or _directed(book, name, m, before)):
                other.add(name)
                continue
            if good and name not in (*good, *book.families) and (said.either.search(text) or "/" in gap or not (also or said.next.fullmatch(gap))):
                unclear = True  # a second place only as a list: "to the site and the feed"
            if any(book.flag(n, "thing") for n in (name, *good)) and good not in ([], [name]) and not said.also.match(gap):
                unclear = True  # "the shelf to the site": one place in two words, not two
            last = m.end()
            if name in book.families:
                other.add(name)
            elif name not in good:
                good.append(name)
    strict = {f for t in good if (f := book.family(t))}
    other -= strict
    if (unclear and (good or other)) or (other - set(good) and (good or other & set(book.families))):
        return Found([], True, good, denied)
    if (strict and not plain(whole)) or (good and not book.readable(whole, names, work=True)):
        return Found([], True, good, denied)  # an unknown word may be a condition
    return Found(good, False, good, denied)


def names_in(ask: dict, run: dict) -> str:
    """Words of the run's title and project, in capitals: so each of them counts as a name (speech.Speech.readable)."""
    names = " ".join(str(x or "") for x in (ask.get("project"), run.get("project"), run.get("title")))
    return f"{names} {names.replace('-', ' ')}".upper()


def unread(ask: dict, run: dict, kind: str = "publish") -> bool:
    """The question or the recommendation has an unknown word: "go" to it may miss a condition.

    A merge can be undone and its question names any work there is, so a recommendation to merge is judged alone."""
    what, names, readable = ask.get("what") or "", names_in(ask, run), current().readable
    go = re.sub(r"[«»“”\"]", " ", ask.get("go") or "")  # quotes in a question hold a name, in a recommendation anything
    return not ((kind == "merge" and current().speech.merge.search(go) or readable(what, names, work=True)) and readable(go, f"{what} {names}", work=True))


def of_kind(text: str, kind: str | None) -> str:
    """Words about a project of this kind: for a web project "to production" is to the site (the place's field `also`). Another store named — no change."""
    book = current()
    if kind not in book.also:
        return text
    name, also, words = book.also[kind]
    named = ((book.name_of(m), m.group()) for m in book.finditer(text))
    if any((n in book.families or book.family(n)) and not words.fullmatch(word) for n, word in named) \
            or any(f"{f}-" in text.lower() for f in book.families):
        return text
    return words.sub(lambda m: m.group() if _is_where(book, name, m.group()) else also["say"], text)


def parse(value: str) -> list[str]:
    """`--to site,play-beta` → a list; unknown — ValueError."""
    names = [x for x in re.split(r"[,\s]+", value.strip()) if x]
    bad = [x for x in names if not current().is_place(x)]
    if bad or not names:
        raise ValueError(", ".join(bad) or "empty")
    return list(dict.fromkeys(names))


def forbids(words: str, places: list[str]) -> str | None:
    """Why the owner's words contradict `--to`; None — they do not."""
    said, speech = find(words), current().speech
    if set(places) <= set(said.targets):
        return None
    book = current()
    named = {book.name_of(m) for m in book.finditer(QUOTED.sub(" ", words))} - set(book.families)
    doubt = bool(speech.negation.search(words) or speech.hold.search(words) or "?" in words)
    if [p for p in places if p in said.denied] or (doubt and not set(places) <= set(said.heard)):
        return "the words hold a refusal, a delay or a condition"
    if doubt and len(said.heard) > 1:
        return "the words hold several places and a condition"
    if doubt and speech.hold.search(words) and not said.denied:
        return "the words hold a delay or a condition"
    if named and not set(places) <= named:
        return f"the owner named another place ({', '.join(sorted(named))})"
    return None


def how(run_id: str, words: str = "<their words>") -> str:
    """The one command with which the dispatcher records a consent to an exact place."""
    if not current().titles():
        return "no publishing places are described yet: tools/dispatch/README.md, \"Publishing places\""
    return (f'`dispatch approve {run_id} publish "{words}" --to <place>`, place: '
            + ", ".join(f"{k} ({v})" for k, v in current().titles().items()))
