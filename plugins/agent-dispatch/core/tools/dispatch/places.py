"""Publishing places: a project describes its place in `publish.json`, the core reads the description and keeps the gates.

The connected descriptions are the list `places` in `hub.json`; the format is "Publishing places" in README.md. Like cards, they are
read from origin/main: a lead cannot loosen one with its branch. A description that is damaged, missing or describes a place twice is
Damaged: publishing is closed until it is repaired. A place that no description names is always closed.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import address  # noqa: E402
import speech  # noqa: E402
import workshop  # noqa: E402

MAIN = "refs/remotes/origin/main"  # the full name: a branch or a tag called "origin/main" would take over the short one
NAME = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
TEXT, FLAG, LIST = str, bool, list
FIELDS = {
    "": {"places": dict, "families": dict, "never": LIST},
    "place": {"title": TEXT, "phrase": TEXT, "words": TEXT, "where": TEXT, "sure": TEXT, "card": FLAG, "object": FLAG, "do_after": FLAG,
              "thing": FLAG, "also": dict, "commands": LIST},
    "also": {"kind": TEXT, "words": TEXT, "say": TEXT},
    "family": {"title": TEXT, "phrase": TEXT, "words": TEXT, "within": TEXT, "commands": LIST},
    "command": {"npm": TEXT, "script": TEXT, "folder": TEXT, "needs": TEXT, "word": TEXT, "unless": LIST, "option": TEXT, "default": TEXT},
    "never": {"why": TEXT, "tool": TEXT, "reads": LIST, "request": TEXT, "host": TEXT, "code": TEXT, "table": TEXT},
}
NEEDED = {"place": ("title", "phrase", "words"), "also": ("kind", "words", "say"), "family": ("title", "phrase", "words", "within"), "never": ("why",)}
PATTERNS = ("words", "where", "sure", "within", "request", "code")


class Damaged(Exception):
    """A description of places is damaged: where a command leads is unknown."""


def _fields(kind: str, data, at: str) -> None:
    """An unknown field is an error: a typo in `card` or `unless` must not change the gates silently."""
    allowed = FIELDS[kind]
    if not isinstance(data, dict):
        raise Damaged(f"{at}: an object is needed")
    for key, value in data.items():
        if key not in allowed:
            raise Damaged(f"{at}: unknown field {key}")
        if not isinstance(value, allowed[key]) or value == "":
            raise Damaged(f"{at}: {key} — wrong value")
        if allowed[key] is LIST and kind in ("command", "never") and not all(isinstance(x, str) for x in value):
            raise Damaged(f"{at}: {key} — a list of strings is needed")
        if key in PATTERNS:
            try:
                bad = re.compile(value).groupindex or re.compile(value, re.I).fullmatch("")
            except re.error as e:
                raise Damaged(f"{at}: {key} — {e}") from e
            if bad:
                raise Damaged(f"{at}: {key} — the expression must not match an empty string or name its groups")
    if missing := [k for k in NEEDED.get(kind, ()) if k not in data]:
        raise Damaged(f"{at}: no field {', '.join(missing)}")


def _commands(items: list, at: str, family: bool) -> None:
    for rule in items:
        _fields("command", rule, f"{at}: commands")
        if ("npm" in rule) == ("script" in rule):
            raise Damaged(f"{at}: commands — exactly one of npm and script is needed")
        if ("option" in rule) != family or ("option" in rule) != ("default" in rule):
            raise Damaged(f"{at}: commands — option and default belong only to a family of places, and only together")


class Book:
    """All the connected descriptions together."""

    def __init__(self, sources: dict[str, dict] | None = None, words: speech.Speech | None = None):
        self.speech = words or speech.Speech()
        self.places: dict[str, dict] = {}
        self.families: dict[str, dict] = {}
        self.never: list[dict] = []
        for path, data in (sources or {}).items():
            self._add(path, data)
        for name, place in self.places.items():
            if place.get("card") and self.family(name):
                raise Damaged(f"{name}: a card does not open places of the family {self.family(name)}, only the owner's consent does")
        self._find = self._compile()
        self.also = {place["also"]["kind"]: (name, place["also"], self._bounded(place["also"]["words"]))
                     for name, place in self.places.items() if "also" in place}

    def _add(self, path: str, data) -> None:
        _fields("", data, path)
        for kind, into in (("place", self.places), ("family", self.families)):
            for name, item in data.get("places" if kind == "place" else "families", {}).items():
                at = f"{path}: {name}"
                if not NAME.fullmatch(name):
                    raise Damaged(f"{at} — name of a place: lowercase Latin letters, digits, hyphens")
                if name in self.places or name in self.families:
                    raise Damaged(f"{at} — this place is already described elsewhere")
                _fields(kind, item, at)
                _commands(item.get("commands", []), at, kind == "family")
                if "also" in item:
                    _fields("also", item["also"], at)
                into[name] = item
        for rule in data.get("never", []):
            _fields("never", rule, f"{path}: never")
            if not {"tool", "request", "code", "table"} & set(rule):
                raise Damaged(f"{path}: never — needs tool, request, code or table")
            self.never.append(rule)

    @staticmethod
    def _bounded(words: str) -> re.Pattern:
        return re.compile(rf"(?<![\w-])(?:{words})(?![\w]|-\w)", re.I)

    def _compile(self) -> re.Pattern:
        """One expression for all places: exact names with a hyphen, words of places, then words of families (a store without a track)."""
        self._names = [*self.places, *self.families]
        exact = "|".join(re.escape(n) for n in self.places if "-" in n)
        parts = ([f"(?P<exact>{exact})"] if exact else [])
        parts += [f"(?P<n{i}>{(self.places.get(n) or self.families[n])['words']})" for i, n in enumerate(self._names)]
        return self._bounded("|".join(parts)) if parts else re.compile(r"(?!)")

    def finditer(self, text: str, start: int = 0, stop: int | None = None):
        return self._find.finditer(text, start, len(text) if stop is None else stop)

    def search(self, text: str, start: int = 0, stop: int | None = None):
        return self._find.search(text, start, len(text) if stop is None else stop)

    def sub(self, replace, text: str) -> str:
        return self._find.sub(replace, text)

    def name_of(self, match: re.Match) -> str:
        return match.group().lower() if match.lastgroup == "exact" else self._names[int(match.lastgroup[1:])]

    def readable(self, text: str, names: str = "", work: bool = False) -> bool:
        """Is every word known, apart from the names of places? (speech.Speech.readable)"""
        return self.speech.readable(self.sub(lambda m: " ", text or ""), names, work)

    def family(self, name: str) -> str | None:
        """The family of a place: play-beta → play. Its places need an exact consent, and only from the owner."""
        return next((f for f in self.families if name.startswith(f + "-")), None)

    def flag(self, name: str, key: str):
        return self.places.get(name, {}).get(key)

    def is_place(self, name: str) -> bool:
        """An exact place: described itself or a track of a described family."""
        family = self.family(name)
        return name in self.places or bool(family and re.fullmatch(r"[a-z0-9][\w.-]*", name[len(family) + 1:]))

    def title(self, name: str) -> str:
        found = self.places.get(name) or self.families.get(name) or self.families.get(self.family(name) or "")
        return found["title"] if found else "the place is not described"

    def titles(self) -> dict[str, str]:
        return {n: p["title"] for n, p in self.places.items()}

    def by_card(self) -> tuple[str, ...]:
        """What a card may allow a lead without the owner's word."""
        return tuple(n for n, p in self.places.items() if p.get("card"))

    def phrases(self) -> list[str]:
        """How to name a place in a question to the owner: "to the site", "to Demo Store, track"."""
        return [p["phrase"] for n, p in self.places.items() if not self.family(n)] + [f["phrase"] for f in self.families.values()]


def _git(root, *args, text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], input=None if text is None else text.encode(), capture_output=True, timeout=30)


def _blobs(root, rev: str, paths: list[str]) -> dict[str, str | None]:
    """Files of a commit in one git call; None — no such file."""
    done = _git(root, "cat-file", "--batch", text="".join(f"{rev}:{p}\n" for p in paths))
    if done.returncode != 0:
        raise Damaged(f"git could not read {rev}: {address.hide(done.stderr.decode(errors='replace').strip())[:200]}")
    out, rest = {}, done.stdout
    for path in paths:
        head, _, rest = rest.partition(b"\n")
        if head.endswith(b" missing"):
            out[path] = None
            continue
        size = int(head.rsplit(b" ", 1)[1])
        out[path], rest = rest[:size].decode("utf-8", errors="replace"), rest[size + 1:]
    return out


def _parse(path: str, text: str | None) -> dict:
    if text is None:
        raise Damaged(f"{path} is listed in {workshop.FILE}, but there is no such file")
    try:
        return json.loads(text)
    except ValueError as e:
        raise Damaged(f"{path}: {e}") from e


def _listed(text: str | None, key: str = "places") -> list[str] | None:
    try:
        return None if text is None else workshop.parse(text).get(key)
    except workshop.Broken as e:
        raise Damaged(str(e)) from e


def listed(root: str | Path, rev: str = MAIN) -> list[str]:
    """The files that decide what counts as publishing: the list itself and what it names."""
    text = _blobs(root, rev, [workshop.FILE])[workshop.FILE]
    return [workshop.FILE, *(_listed(text) or []), *(_listed(text, "words") or [])]


def _speech(texts: dict[str, str | None]) -> speech.Speech:
    try:
        return speech.Speech(*((p, speech.parse(p, text if text is not None else "")) for p, text in texts.items()))
    except speech.Broken as e:
        raise Damaged(str(e)) from e


def load(root: str | Path, rev: str | None = MAIN, strict: bool = False) -> Book:
    """Descriptions from the commit `rev`. It has no places yet (a new workshop) or rev=None — from the files of the copy.

    strict — there is no such commit: Damaged, not the files of the copy, which an agent could have changed."""
    root = Path(root)
    if rev and _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}").returncode == 0:
        hub = _blobs(root, rev, [workshop.FILE])[workshop.FILE]
        paths, words = _listed(hub), _listed(hub, "words") or []
        if paths is not None or words:
            texts = _blobs(root, rev, [*(paths or []), *words])
            return Book({p: _parse(p, texts[p]) for p in paths or []}, _speech({p: texts[p] for p in words}))
    elif strict:
        raise Damaged(f"{root} has no {rev}, update it: git fetch origin")
    own = root / workshop.FILE
    hub = own.read_text(encoding="utf-8", errors="replace") if own.is_file() else None
    paths, words = _listed(hub) or [], _listed(hub, "words") or []
    absent = [p for p in (*paths, *words) if not (root / p).is_file()]  # a sparse copy: the file is in git but not on disk
    texts = _blobs(root, "HEAD", absent) if absent else {}
    texts |= {p: (root / p).read_text(encoding="utf-8", errors="replace") for p in (*paths, *words) if p not in texts}
    return Book({p: _parse(p, texts[p]) for p in paths}, _speech({p: texts[p] for p in words}))


def never_left(root: str | Path) -> list[dict]:
    """The `never` bans from the descriptions in main that are still sound: a damaged one does not lift the others."""
    out = []
    try:
        try:
            paths = _listed(_blobs(root, MAIN, [workshop.FILE])[workshop.FILE]) or []
        except Damaged:  # the list itself is broken: descriptions are found by file name
            names = _git(root, "ls-tree", "-r", "-z", "--name-only", MAIN).stdout.decode(errors="replace").split("\0")
            paths = [p for p in names if p.rsplit("/", 1)[-1] == "publish.json"]
        texts = _blobs(root, MAIN, paths)
    except (Damaged, OSError, subprocess.SubprocessError):
        return out
    for path, text in texts.items():
        try:
            out += Book({path: {"never": _parse(path, text).get("never", [])}}).never
        except (Damaged, AttributeError, TypeError):
            continue
    return out


_current: Book | None = None


def use(book: Book | None) -> None:
    """Which descriptions this process uses; None — read them again when first needed."""
    global _current
    _current = book


def current() -> Book:
    if _current is None:
        use(load(workshop.HUB))
    return _current
