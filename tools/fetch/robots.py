"""The rules of robots.txt by RFC 9309. The parser of Python itself does not know `*` and `$` in a path and takes the first rule instead of the longest."""
from __future__ import annotations

from urllib.parse import urlsplit

from addresses import one_spelling


def covers(pattern: str, path: str) -> bool:
    """Does the pattern of a rule match the path; without regular expressions: a long row of stars must not hang the loader."""
    end = pattern.endswith("$")
    first, *rest = pattern.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not end or at == len(path)
    for piece in rest[:-1]:
        found = path.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return path.endswith(rest[-1]) and len(path) - len(rest[-1]) >= at if end else path.find(rest[-1], at) >= 0


class Rules:
    def __init__(self, text: str = ""):
        self.groups: dict[str, list[tuple[bool, str]]] = {}  # name → (allowed, pattern)
        self.delays: dict[str, float] = {}
        names, open_names = [], False
        for line in text.removeprefix("\ufeff").splitlines():
            key, sep, value = line.partition("#")[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if not sep:
                continue
            if key == "user-agent":
                names = names if open_names else []
                names.append(value.split("/")[0].strip().lower())
                self.groups.setdefault(names[-1], [])
                open_names = True
            elif key in ("allow", "disallow", "crawl-delay"):
                open_names = False
                for name in names:
                    if key != "crawl-delay":
                        self.groups[name] += [(key == "allow", one_spelling(value))] if value else []
                    elif value.replace(".", "", 1).isdecimal():
                        self.delays[name] = float(value)

    def _name(self, name: str) -> str:
        return name if name in self.groups else "*"

    def forbids(self, url: str, names: tuple[str, ...]) -> str | None:
        """The rule that closes this address to one of the names, or None. The longest rule counts, of two equal ones — Allow."""
        parts = urlsplit(url)
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        if path == "/robots.txt":
            return None
        for name in names:
            group = self._name(name)
            hits = [(len(p), allowed, p) for allowed, p in self.groups.get(group, []) if covers(p, path)]
            if hits and not max(hits)[1]:
                return f"Disallow: {max(hits)[2]} (User-agent: {group})"
        return None

    def delay(self, names: tuple[str, ...]) -> float:
        return max(self.delays.get(self._name(n), 0) for n in names)
