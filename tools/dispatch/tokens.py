"""`dispatch tokens`: how many tokens Claude Code and Codex have spent on this computer, by day and model or by run. Only sums: no texts, no names of
chats; a run is named by its identifier. For a researcher who studies consumption: the journals themselves are closed to it (reader_shell.py)."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import json
import os
from pathlib import Path
import re

import closed_places

KINDS = ("input", "cache_write", "cache_read", "output")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/\[\]-]{0,80}")  # anything else in this field is not a name and is not printed
WORKERS = 4
DAYS = 30
DISPATCHER, OTHER = "dispatcher", "other"  # no identifier of a run looks like this: it ends with a date and a time
BRIEF = re.compile(r"[^/~]{1,80}[/~][^\n?]*/briefs/([\w.-]+)\.md(?![\w-])[^?]{0,400}\Z")  # how an agent is started (agents.POINTER), in any language of the workshop
WOKEN = ("Stop hook blocking error", "dispatch watch: ")  # the watcher wakes only the dispatcher; in Codex: codex_wake.SAY


def claude(o: dict):
    """(id of the answer, model, tokens) or None."""
    msg = o.get("message")
    u = msg.get("usage") if isinstance(msg, dict) else None
    if not isinstance(u, dict):
        return None
    return msg.get("id"), msg.get("model"), [u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")]


def codex(o: dict):
    """The same; its input includes what was read from the cache and written to it."""
    p = o.get("payload")
    u = p.get("usage") if o.get("type") == "token_usage_record" and isinstance(p, dict) else None
    if not isinstance(u, dict):
        return None
    read, write = u.get("cached_input_tokens") or 0, u.get("cache_write_input_tokens") or 0
    return p.get("response_id"), p.get("model"), [max(0, (u.get("input_tokens") or 0) - read - write), write, read, u.get("output_tokens") or 0]


def said(o: dict) -> str:
    """The words of a message that came into the chat; the output of a tool is not one."""
    p = o.get("payload")
    msg = o.get("message") if o.get("type") == "user" else p if isinstance(p, dict) and p.get("type") == "message" and p.get("role") == "user" else None
    words = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(words, list):
        words = "\n".join(str(x.get("text") or "") for x in words if isinstance(x, dict))
    return words.strip() if isinstance(words, str) else ""


def whose(path: str) -> str | None:
    """What the chat itself says: the name in the path of its brief, DISPATCHER or None."""
    answered = False
    try:
        with open(path, "rb") as f:
            for line in f:
                answered = answered or b'"usage"' in line
                brief, woken = not answered and b"/briefs/" in line, b"dispatch watch: " in line or b"its watcher, not the person]" in line
                if not brief and not woken:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                words = said(o) if isinstance(o, dict) else ""
                if brief and (m := BRIEF.match(words)):
                    return m[1]
                origin = o.get("origin") if isinstance(o, dict) else None
                if woken and (isinstance(origin, dict) and origin.get("kind") == "task-notification" and all(w in words for w in WOKEN)
                              or "payload" in o and re.match(r"\[[^\]\n]*: its watcher, not the person\]", words)):
                    return DISPATCHER
    except OSError:
        pass
    return None


def codex_head(path: str) -> tuple[str, str]:
    """(chat, the chat it helps or itself)."""
    try:
        with open(path, "rb") as f:
            p = json.loads(f.readline()).get("payload")
    except (OSError, ValueError, AttributeError):
        p = None
    p = p if isinstance(p, dict) else {}
    own = str(p.get("id") or path)
    return own, str(p.get("session_id") or p["parent_thread_id"]) if p.get("parent_thread_id") else own


def is_claude(path: str) -> bool:
    return closed_places.homes()[1] / "projects" in Path(path).parents


def is_helper(path: str) -> bool:
    """A subagent of Claude Code has its own file in the folder of its chat: <project>/<chat>/subagents/…"""
    return len(Path(path).relative_to(closed_places.homes()[1] / "projects").parts) > 2


def owners(files: list[str], state: Path, pool, roles: bool = False) -> dict[str, str]:
    """file → the run it belongs to, DISPATCHER or OTHER. A helper's file belongs to the chat that started it, a researcher or a worker of a lead — to that lead.
    roles — the role of the chat's own run instead of its name."""
    codex_home, claude_home = closed_places.homes()
    chats, main = claude_home / "projects", {}
    threads = {p.stem[-36:]: str(p) for p in (codex_home / "sessions").glob("**/*.jsonl")}
    for f in files:
        if chats in Path(f).parents:
            folder, chat = Path(f).relative_to(chats).parts[:2]
            main[f] = str(chats / folder / f"{chat.removesuffix('.jsonl')}.jsonl")
        else:
            own, root = codex_head(f)
            main[f] = f if own == root else threads.get(root, f)
    roots = sorted(set(main.values()))
    runs = {}
    for f in (state / "runs").glob("*.json"):
        try:
            runs[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            runs[f.stem] = {}
    try:
        named = str(json.loads((state / "dispatcher.json").read_text(encoding="utf-8"))["session_id"])
    except (OSError, ValueError, KeyError, TypeError):
        named = None

    def owner(root: str, name: str | None) -> str:
        if name in runs and roles:
            return str(runs[name].get("role")) if isinstance(runs[name], dict) else OTHER
        if name in runs:
            passed = set()
            while name not in passed and isinstance(r := runs[name], dict) and r.get("role") != "lead" and r.get("parent") in runs:
                passed.add(name)
                name = r["parent"]
            return name
        return DISPATCHER if name == DISPATCHER or named and Path(root).stem.endswith(named) else OTHER

    known = {root: owner(root, name) for root, name in zip(roots, pool.map(whose, roots, chunksize=4))}
    return {f: known[root] for f, root in main.items()}


def answers(path: str) -> dict[str, tuple[str, str, list[int]]]:
    """id → (day here, model, tokens). One answer takes several lines with the same id: the largest is taken, not the sum."""
    out: dict[str, tuple[str, str, list[int]]] = {}
    try:
        with open(path, "rb") as f:
            for no, line in enumerate(f):
                if b'"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                    got = (claude(o) or codex(o)) if isinstance(o, dict) else None
                    day = dt.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).astimezone().date().isoformat() if got else ""
                except (ValueError, KeyError, AttributeError, TypeError):
                    continue
                if got:
                    keep(out, got[0] or f"{path}:{no}", (day, got[1] if MODEL.fullmatch(str(got[1])) else "other", got[2]))
    except OSError:
        pass
    return out


def keep(found: dict, key: str, new: tuple) -> None:
    old = found.get(key)
    found[key] = (min(old[0], new[0]), old[1], [max(a, b) for a, b in zip(old[2], new[2])]) if old else new


def journals(since: dt.date) -> list[str]:
    """The files touched since that day, the largest first."""
    start = dt.datetime.combine(since, dt.time()).timestamp()
    codex_home, claude_home = closed_places.homes()
    files = []
    for path in (*(claude_home / "projects").glob("**/*.jsonl"), *(codex_home / "sessions").glob("**/*.jsonl")):
        try:
            if path.stat().st_mtime >= start:  # untouched since: nothing of the period inside
                files.append((path.stat().st_size, str(path)))
        except OSError:
            continue
    return [p for _, p in sorted(files, reverse=True)]


def spent(since: dt.date, until: dt.date, state: Path | None = None) -> list[tuple[str, str, str, list[int]]]:
    """(day, model, whose, tokens) of every answer of the period, each once. Whose — only with the state folder, otherwise OTHER."""
    paths = journals(since)
    found: dict[str, tuple[str, str, list[int]]] = {}  # over all files: a chat continued in a new file copies the old records
    belongs: dict[str, str] = {}
    with ProcessPoolExecutor(WORKERS) as pool:
        owner = owners(paths, state, pool) if state else {}
        for path, part in zip(paths, pool.map(answers, paths)):
            mine = owner.get(path, OTHER)
            for key, value in part.items():
                keep(found, key, value)
                belongs[key] = min(belongs.get(key, mine), mine, key=lambda w: (w == OTHER, w == DISPATCHER, w))  # a copy in a chat nobody knows does not take it away
    return [(day, model, belongs[key], n) for key, (day, model, n) in found.items() if since.isoformat() <= day <= until.isoformat() and any(n)]


def summed(pairs) -> dict[tuple, list[int]]:
    sums: dict[tuple, list[int]] = {}
    for key, n in pairs:
        sums[key] = [a + b for a, b in zip(sums.get(key, [0] * 4), n)]
    return sums


def rows(since: dt.date, until: dt.date) -> list[dict]:
    sums = summed(((day, model), n) for day, model, _, n in spent(since, until))
    return [{"day": day, "model": model, **dict(zip(KINDS, n))} for (day, model), n in sorted(sums.items())]


def run_rows(since: dt.date, until: dt.date, state: Path) -> list[dict]:
    sums = summed(((run, model), n) for _, model, run, n in spent(since, until, state))
    return [{"run": run, "model": model, **dict(zip(KINDS, n))} for (run, model), n in sorted(sums.items())]


def aligned(lines: list[list[str]], names: int) -> str:
    """The first columns are names, the rest are numbers."""
    wide = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
    return "\n".join("  ".join(w.ljust(n) if i < names else w.rjust(n) for i, (w, n) in enumerate(zip(line, wide))) for line in lines)


def run_table(found: list[dict]) -> str:
    """The dispatcher, the runs from the largest, the rest, the total. Share — of all tokens, whatever their kind."""
    sums = summed((r["run"], [r[k] for k in KINDS]) for r in found)
    whole = [sum(n) for n in zip(*sums.values())]
    order = sorted(sums, key=lambda run: (run != DISPATCHER, run == OTHER, -sum(sums[run]), run))
    return aligned([["run", "share", *KINDS], *([run, f"{100 * sum(n) / sum(whole):.1f}%", *map(str, n)] for run, n in [*((r, sums[r]) for r in order), ("total", whole)])], 1)


def table(found: list[dict]) -> str:
    total: dict[str, list[int]] = {}
    for r in found:
        total[r["model"]] = [a + r[k] for a, k in zip(total.get(r["model"], [0] * 4), KINDS)]
    lines = [["day", "model", *KINDS], *([r["day"], r["model"], *(str(r[k]) for k in KINDS)] for r in found),
             *(["total", model, *map(str, spent)] for model, spent in sorted(total.items()))]
    return aligned(lines, 2)


def command(days: int | None, since: dt.date | None, until: dt.date | None, as_json: bool, state: Path | None = None, by_pause: bool = False) -> str:
    """state — the folder with the runs: the split is by run, without it by day. by_pause — pauses.py instead, it needs the state too."""
    until = until or dt.date.today()
    since = since or until - dt.timedelta(days=min(max(days or DAYS, 1), 3650) - 1)
    try:
        for folder in (*closed_places.chat_folders(), *([state / "runs"] if state else [])):
            if folder.is_dir():
                os.listdir(folder)
    except PermissionError:
        return ("The journals are closed to this command. For a researcher it goes out only alone in its call, without a pipe, a redirection or `cd`: "
                '"$UML_HUB/tools/dispatch/dispatch" tokens --days 30 [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--by-run | --pauses] [--json]')
    if by_pause:
        import pauses  # it is built on this file
        return pauses.command(since, until, as_json, state)
    found = run_rows(since, until, state) if state else rows(since, until)
    if as_json:
        return json.dumps({"since": since.isoformat(), "until": until.isoformat(), "rows": found}, indent=1)
    return (run_table if state else table)(found) if found else f"No tokens from {since} to {until}."
