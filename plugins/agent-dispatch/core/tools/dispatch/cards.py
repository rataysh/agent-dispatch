"""The dispatcher's shared agreements in code: reading the header of a PROJECT.md card and the states of runs.

One source for tools/dispatch, tools/worktree and tools/worktree-gc; they import this file by path.
No dependencies: only the standard library.
"""
from __future__ import annotations

import json
import posixpath
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import speech  # noqa: E402

_STATES = json.loads((Path(__file__).resolve().parent / "run-states.json").read_text())
ACTIVE_RUN_STATES = tuple(_STATES["active"])      # the run goes on: do not touch its copy
FINISHED_RUN_STATES = tuple(_STATES["finished"])  # the run is finished: worktree-gc may remove its copy


def parse_status(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z_]+)\s*:\s*(.*)$", line)
        if m and m.group(1) not in out:
            out[m.group(1)] = m.group(2).strip()
    return out


def run_open(run: dict, status: dict) -> bool:
    """The run goes on: also a merged one, if the lead's status is active (it continues after the merge)."""
    state = str(run.get("state", "")).lower()
    return state not in FINISHED_RUN_STATES or (
        state == "merged" and bool(re.match(r"active\b", status.get("state") or "", re.I)))


def is_none(v) -> bool:
    return speech.local().is_none(v)


def run_waits(run: dict, status: dict, asks: list[dict], workers: list[tuple[str, dict, dict]] = ()) -> str:
    """Why the run's task is not closed; '' — closed, the copy may be removed. Unclear means not closed.

    asks — items of asks.json, workers — (name, run, status) of its workers."""
    need, state = status.get("needs_owner"), str(run.get("state") or "").lower()
    said = (str(status.get("state") or "").split() or [""])[0].lower()
    if not is_none(need) and not any(a.get("run") == run["run_id"] and a.get("raw") == need and a.get("status") == "answered" for a in asks):
        return "waits for the owner's answer"
    for name, worker, st in workers:
        if run_open(worker, st) and not str(st.get("state") or "").startswith("done"):
            return f"worker {name} is working"
    if state in FINISHED_RUN_STATES and state != "merged":
        return ""
    if said != "done":
        return f"{'merged, but ' if state == 'merged' else ''}the lead has not finished (status: {said or 'none'})"
    if state == "merged":
        return ""
    if run.get("role") == "research":
        report = Path(run.get("report") or "/nonexistent")
        return "" if report.is_file() and report.stat().st_size else "no report"
    if run.get("role") != "worker" and not is_none(status.get("nothing_to_ship")):
        return ""
    return "finished, but not merged"


_KEY = re.compile(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$")
_ITEM = re.compile(r"^\s*-\s+(.*)$|^\s*-$")


def strip_comment(value: str) -> str:
    """Remove a comment `# …` outside quotes; `#` inside "…" or '…' stays, and \\" does not end "…"."""
    quote, skip = None, False
    for i, ch in enumerate(value):
        if skip:
            skip = False
        elif quote:
            skip = quote == '"' and ch == "\\"
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and (i == 0 or value[i - 1] in " \t"):
            return value[:i].rstrip()
    return value.strip()


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        # only \" and \\ are undone, as `connect` writes them: a hand-written "grep '\.py'" stays as it is
        return re.sub(r'\\(["\\])', r"\1", value[1:-1]) if value[0] == '"' else value[1:-1]
    return value


def split_list(inner: str) -> list[str]:
    """`a, "b, c", 'd'` → ['a', 'b, c', 'd'] (a comma inside quotes does not split)."""
    items, cur, quote = [], "", None
    for ch in inner:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
            cur += ch
        elif ch == ",":
            items.append(cur)
            cur = ""
        else:
            cur += ch
    items.append(cur)
    return [unquote(x) for x in items if unquote(x)]


def scalar(value: str):
    if value.startswith("[") and value.endswith("]"):
        return split_list(value[1:-1])
    if value.lower() in ("true", "false"):
        return value.lower() == "true"
    return unquote(value)


def parse_card(text: str) -> dict:
    """The YAML header of a PROJECT.md card → dict.

    Understands: `key: value`, comments after ` #` (outside quotes), quoted values (`#`, `&&` may be inside),
    true/false, lists `[a, b]` and as a block (`key:` and lines `  - a`). No header — {}.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict = {}
    block_key = None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if block_key is not None:
            m = _ITEM.match(line)
            if m:
                item = unquote(strip_comment(m.group(1) or ""))
                if item:
                    out[block_key].append(item)
                continue
            block_key = None
        m = _KEY.match(line)
        if not m:
            continue
        key, value = m.group(1), strip_comment(m.group(2))
        if value == "":
            out[key] = []
            block_key = key
        else:
            out[key] = scalar(value)
    return out


def read_card(text: str, places=None) -> tuple[dict, list[str]]:
    """(the card, what is damaged or wrong in it). parse_card skips what it does not know — here it is named.

    places — the places a card may open (places.Book.by_card); None — do not compare them."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, ["no header \"---\""]
    end = next((i for i, x in enumerate(lines[1:], 1) if x.strip() == "---"), None)
    if end is None:
        return {}, ["the header is not closed with \"---\""]
    body = [x for x in lines[1:end] if x.strip() and not x.lstrip().startswith("#")]
    out = [f"unclear line \"{x.strip()[:60]}\"" for x in body if not (_KEY.match(x) or _ITEM.match(x))]
    keys = [m.group(1) for x in body if (m := _KEY.match(x))]
    out += [f"{k} is written twice" for k in dict.fromkeys(keys) if keys.count(k) > 1]
    card = parse_card(text)
    return card, out + card_problems(card, places)


def as_list(value) -> list[str]:
    if value is None or value == "" or value is False:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


# ---------------------------------------------------------------- policy fields and the write scope

STRICTNESS = ("draft", "prototype", "strict")
ALWAYS_WRITABLE = ("work/problems",)


def publish_channels(card: dict) -> list[str]:
    return [c for c in as_list(card.get("publish")) if c.lower() != "none"]


def card_problems(card: dict, places=None) -> list[str]:
    """Wrong values of the policy fields; an empty list — the card is fine."""
    out = []
    if card.get("strictness") not in (None, *STRICTNESS):
        out.append(f"strictness: {card['strictness']} — only {' | '.join(STRICTNESS)}")
    if not isinstance(card.get("validate", False), bool):
        out.append(f"validate: {card['validate']} — only true | false")
    if card.get("strictness") == "strict" and card.get("validate") is not True:
        out.append("strictness: strict needs validate: true")
    bad = [c for c in publish_channels(card) if places is not None and c not in places]
    if bad:
        out.append(f"publish: {', '.join(bad)} — only none" + (f" or a list of {', '.join(places)}" if places else ": there are no places a card opens"))
    if card.get("workspace") not in (None, "light", "main"):
        out.append(f"workspace: {card['workspace']} — only light | main")
    return out


def split_scope(text: str) -> list[str]:
    """`projects/a/src/, tools/x` → ['projects/a/src', 'tools/x']; '.' — the whole copy."""
    items = [p.strip("`'\"").removeprefix("./") for p in re.split(r"[,\s]+", text or "")]
    return [posixpath.normpath(p) for p in items if p]


def in_scope(rel: str, scope: list[str], always=ALWAYS_WRITABLE) -> bool:
    return any(s == "." or rel == s or rel.startswith(s + "/") for s in (*scope, *always))


def is_new(rel: str, fresh: dict | None) -> bool:
    """A run that makes a new project (`new_in` of its record): the path lies in a folder of projects that was not there at the start."""
    if not isinstance(fresh, dict) or not rel.startswith(str(fresh.get("in")) + "/"):
        return False
    name, _, rest = rel[len(fresh["in"]) + 1:].partition("/")
    return bool(name) and name not in (".", "..") and name.casefold() not in {str(k).casefold() for k in fresh.get("known") or []}


def always_writable(home=None) -> tuple[str, ...]:
    """The problem journal: a project from another repository (repos.Home) has its own; a record in the workshop's copy would be lost.
    For a guest — in the state folder: the journal does not go into someone else's repository."""
    if home and home.guest:
        return ()
    return tuple(home.inside(p) for p in ALWAYS_WRITABLE) if home else ALWAYS_WRITABLE


def default_scope(project: str, card: dict, home=None) -> list[str]:
    """The project's folder and sparse_extra. sparse_read is not included: those folders are read-only in the copy.

    home (repos.Home) — a project in another repository: the card's paths start at its root and do not leave it."""
    if home:
        return [home.where, *(home.inside(p.strip("/")) for p in as_list(card.get("sparse_extra")))]
    if project == "hub":
        return ["."]
    return [f"projects/{project}", *(p.strip("/") for p in as_list(card.get("sparse_extra")))]
