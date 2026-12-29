"""The words by which code recognises consent, refusal, conditions and roles. English is built in: `words/en.json`.

A workshop adds other languages with files of its own, listed in `words` of `hub.json`; the format is "Other languages" in README.md.
Text in a language nobody described is never consent to publish: `readable` says no, and the dispatcher asks the person again.
Consents use the words from origin/main (places.Book.speech), so a branch cannot loosen them; forms and roles use the files on disk (local()).
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workshop  # noqa: E402

ENGLISH = Path(__file__).resolve().parent / "words" / "en.json"
# Lists of whole words or phrases (regular expressions).
WORDS = ("yes", "soft_yes", "now", "no_first", "limited", "condition", "what_condition", "simple", "merge", "publish", "not_publish", "does", "action",
         "join", "either", "but", "filler", "doubt", "not", "plain", "known", "not_a_ban", "work", "owner_step", "recommendation", "done", "none")
# Lists of expressions the code places itself: against the text before a place, after it, or a whole clause.
SHAPES = ("adjective", "towards", "updates", "elsewhere", "refusal", "merge_of", "next", "do_after", "compound", "claim", "not_verified", "protection",
          "effort_by_owner", "stale", "work_refused", "displeased", "maybe_displeased", "error", "no_errors", "lock_busy", "lead_start", "secret_name",
          "idle", "idle_besides", "idle_branch", "to_dispatcher", "new_project")
FIELDS = {"letters": str, "old": dict, **{k: list for k in WORDS + SHAPES}}
QUOTED = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"\n]*\"")
VERSION = re.compile(r"(?<![\w.])v?\d+(?:\.\d+)*(?![\w.]*\w|\s*%)")
CHEERS = set("👍👌✅✔☑🚀🎉🔥✨👏🙏💪😀😃😄😁😊🙂😍🥳❤💯⭐🏼🏻🏽🏾🏿")  # signs that add nothing to a consent
TOKEN = re.compile(r"[^\W_](?:[\w'’-]*\w)?")


class Broken(ValueError):
    """A words file is damaged: what counts as consent is unknown."""


def parse(name: str, text: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Broken(f"{name}: {e}") from e
    if not isinstance(data, dict):
        raise Broken(f"{name}: an object is needed")
    for key, value in data.items():
        if key not in FIELDS or not isinstance(value, FIELDS[key]) or not value:
            raise Broken(f"{name}: {key}: unknown field or wrong value")
        if any(not isinstance(x, str) or not x for x in (value.values() if isinstance(value, dict) else value)):
            raise Broken(f"{name}: {key}: only non-empty strings")
    return data


class Speech:
    """All the languages of a workshop together: English and the files it added."""

    def __init__(self, *more: tuple[str, dict]):
        self.sources = [(ENGLISH.name, parse(ENGLISH.name, ENGLISH.read_text(encoding="utf-8"))), *more]
        self.old = {k: v for _, data in self.sources for k, v in data.get("old", {}).items()}
        letters = "".join(data.get("letters", "") for _, data in self.sources)
        try:
            self.script = re.compile(f"[{letters}]", re.I) if letters else re.compile(r"(?!)")
            for key in WORDS:
                setattr(self, key, re.compile(rf"(?<!\w)(?:{self.any(key)})(?!\w)", re.I))
            for key in SHAPES:
                setattr(self, key, re.compile(self.any(key), re.I | re.M))
            for key in ("yes", "soft_yes", "now", "no_first"):  # an answer begins with it
                setattr(self, key, re.compile(rf"^\s*(?:{self.any(key)})(?!\w)", re.I))
            for key in ("towards", "updates", "elsewhere"):  # right before the place
                setattr(self, key, re.compile(rf"(?:{self.any(key)})$", re.I))
            self.simple, self.filler = (re.compile(rf"(?:\W|\d+|(?<!\w)(?:{self.any(k)})(?!\w))*", re.I) for k in ("simple", "filler"))
            self.plain = re.compile(rf"(?:[^\w%]|_|(?<!\w)(?:{self.any('plain')})(?!\w))*", re.I)
            self.action = re.compile(rf"(?<!\w)(?:{self.any('does')}|{self.any('action')})(?!\w)", re.I)
            self.negation = re.compile(rf"(?<!\w)(?:{self.any('not')}|{self.any('doubt')})(?!\w)", re.I)
            self.hold = re.compile(rf"(?<!\w)(?:{self.any('doubt')})(?!\w)|^\W*(?:{self.any('refusal')})\W*$", re.I)
            self.also = re.compile(rf"\s*(?:/|(?:{self.any('join')})(?=\s))\s*", re.I)
            hard = rf"[;!?\n]|\.(?=\s|$)|(?<!\w)(?:{self.any('but')})(?!\w)"  # a negation does not reach past it
            self.breaks = re.compile(rf"(?P<hard>{hard})|[,:()«»“”]|\s[—–-]\s", re.I)
            every = "|".join(self.any(k) for k in WORDS if k != "work")
            self.vocabulary = re.compile(rf"(?<!\w)(?:{every})(?!\w)", re.I)
            self.subject = re.compile(rf"(?<!\w)(?:{every}|{self.any('work')})(?!\w)", re.I)
        except re.error as e:
            raise Broken(f"words: {e}") from e

    def any(self, key: str) -> str:
        """Alternatives of every language; `@does@` inside one stands for the same language's list `does`."""
        out = []
        for name, data in self.sources:
            for item in data.get(key, []):
                def fill(m, data=data, name=name, item=item):
                    if not isinstance(data.get(m[1]), list) or "@" in "".join(data[m[1]]):
                        raise Broken(f"{name}: {key}: no plain list {m[1]} for {item!r}")
                    return "(?:" + "|".join(data[m[1]]) + ")"
                out.append(re.sub(r"@(\w+)@", fill, item))
        return "|".join(out) or "(?!)"

    def lists(self, key: str) -> list[re.Pattern]:
        """The same expressions one by one: how many of them match is a measure."""
        return [re.compile(x, re.I) for _, data in self.sources for x in data.get(key, [])]

    def is_none(self, value) -> bool:
        text = str(value or "").strip().lower()
        return text in ("", "none", "-", "—") or bool(self.none.fullmatch(text))

    def readable(self, text: str, names: str = "", work: bool = False) -> bool:
        """Is every word of this text known? A person's phrase with an unknown word may hold a condition the code cannot see.

        A text in the script of a described language (`letters`) is judged by the words that language does know. names — text whose words
        may be repeated, if they look like names: the question, the project. work — an agent's question: it may also use words of the work itself
        (`work`: game, button, tests), and what it quotes is a name; a person's quotes are read like the rest."""
        text = VERSION.sub(" ", QUOTED.sub(" ", text or "") if work else text or "")
        if any(ch.isalpha() and not ch.isascii() and not self.script.match(ch) for ch in text):
            return False
        if self.script.search(text):
            return True
        if "%" in text or any(unicodedata.category(ch) == "So" and ch not in CHEERS for ch in text):
            return False  # a share of the audience; a sign such as "thumbs down"
        spans = [m.span() for m in (self.subject if work else self.vocabulary).finditer(text)]
        allowed = {w.lower() for w in TOKEN.findall(names) if w != w.lower() or re.search(r"[\d-]", w)}
        for m in TOKEN.finditer(text):
            if not (any(a <= m.start() and m.end() <= b for a, b in spans) or m.group().lower() in allowed):
                return False
        return True


_local: dict[Path, Speech] = {}


def local(hub: Path | None = None) -> Speech:
    """The words on disk, for forms and roles. A damaged file does not stop work: English stays."""
    hub = Path(hub or workshop.HUB)
    if hub not in _local:
        try:
            listed = workshop.config(hub).get("words", [])
            _local[hub] = Speech(*((p, parse(p, (hub / p).read_text(encoding="utf-8"))) for p in listed))
        except (OSError, ValueError):
            _local[hub] = Speech()
    return _local[hub]
