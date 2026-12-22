"""Fixes chosen earlier: <state folder>/retro/fixes.json — [{"what", "sign", "since"}]."""
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dispatch"))
import workshop  # noqa: E402


def path(state=None):
    return os.path.join(state or workshop.state_dir(), "retro", "fixes.json")


def read(file):
    """The list of fixes; no file — empty; damaged — ValueError with a clear message."""
    if not os.path.exists(file):
        return []
    try:
        with open(file, encoding="utf-8") as fh:
            data = json.load(fh)
        out = []
        for x in data:
            since = datetime.fromisoformat(x["since"])
            out.append((x["what"], re.compile(x["sign"], re.I), since.timestamp()))
        return out
    except (ValueError, KeyError, TypeError, re.error) as err:
        raise ValueError(f'{file}: needs a list of {{"what", "sign", "since": "YYYY-MM-DD[THH:MM]"}} — {err}') from err


def check(fix, found):
    """(before the fix, after it, the first place after) over the places of all moments of the period."""
    _, sign, since = fix
    hits = {}
    for m in found:
        for p in m.places:
            if sign.search(m.title) or sign.search(p.quote):
                hits[(p.chat.key, p.line)] = p
    after = sorted((p for p in hits.values() if p.ts >= since), key=lambda p: p.ts)
    return len(hits) - len(after), len(after), after[0] if after else None
