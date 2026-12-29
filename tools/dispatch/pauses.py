"""`dispatch tokens --pauses`: what of a talk was written to the prompt cache again, after how long a pause and why. Only sums, as in tokens.py: no texts, no names.
Claude Code only: the journals of Codex do not say how long its cache lives.

A pause is from the previous request of the same chat to this one, by the first line of each answer. A request writes again what it could have read: the context of
the previous request less what it did read. From BIG tokens on it is a rewrite with one reason; the first request of a chat is there too, though it writes for the first time."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import json
from pathlib import Path

import tokens

BIG = 10_000
HOUR = 3600
PAUSES = ("first", "<=5m", "5m-1h", ">1h")
CONTEXTS = ("<100k", "100-200k", ">200k")
ROLES = (tokens.DISPATCHER, "lead", "worker", "research", "subagent", tokens.OTHER)
REASONS = ("first request", "compaction", "model changed", "expired", "other")
SPENT = ("input", "write_5m", "write_1h", "cache_read", "output")


def requests(path: str) -> dict[str, dict]:
    """id → the request with what was before it in this file. One answer takes several lines with the same id: the largest numbers are taken."""
    out: dict[str, dict] = {}
    last, compacted = None, False
    try:
        with open(path, "rb") as f:
            for no, line in enumerate(f):
                if b'"usage"' not in line and b'"compact_boundary"' not in line:
                    continue
                try:
                    o = json.loads(line)
                    if not isinstance(o, dict):
                        continue
                    if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
                        compacted = True
                        continue
                    got = tokens.claude(o)
                    if not got or not any(got[2]):  # an error shown as an answer is not a request
                        continue
                    at = dt.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00"))
                    split = o["message"]["usage"].get("cache_creation")
                    hour = (split.get("ephemeral_1h_input_tokens") or 0) if isinstance(split, dict) else 0
                    new, write, read, said = got[2]
                    n = [new, max(0, write - hour), hour, read, said]
                except (ValueError, KeyError, AttributeError, TypeError):
                    continue
                key = got[0] or f"{path}:{no}"
                if key in out:
                    out[key]["n"] = [max(a, b) for a, b in zip(out[key]["n"], n)]
                    continue
                out[key] = last = {"at": at, "model": got[1] if tokens.MODEL.fullmatch(str(got[1])) else "other", "n": n, "before": last, "compacted": compacted}
                compacted = False
    except OSError:
        pass
    lives = None
    for r in out.values():
        r.update(judged(r, lives))
        lives = HOUR if r["n"][2] else 300 if r["n"][1] else lives  # a request that wrote nothing prolongs what was written before
    for r in out.values():
        del r["before"], r["compacted"]
    return out


def judged(r: dict, lives: int | None) -> dict:
    """The pause, the context, what was written again and why. lives — how long the cache of the previous request is kept, seconds."""
    new, short, hour, read, _ = r["n"]
    context, write, before = new + short + hour + read, short + hour, r["before"]
    size = CONTEXTS[(context >= 100_000) + (context > 200_000)]
    if not before:
        return {"pause": "first", "context": size, "again": write, "why": "first request"}
    pause = (r["at"] - before["at"]).total_seconds()
    again = min(write, max(0, sum(before["n"][:4]) - read))
    why = ("compaction" if r["compacted"] else "model changed" if r["model"] != before["model"] else "expired" if lives and pause > lives else "other")
    return {"pause": PAUSES[1 + (pause > 300) + (pause > HOUR)], "context": size, "again": again, "why": why}


def found(since: dt.date, until: dt.date, state: Path) -> list[tuple[str, dict]]:
    """(role, request) of the period, each request once: a chat continued in a new file copies the old records."""
    paths = [p for p in tokens.journals(since) if tokens.is_claude(p)]
    best: dict[str, tuple[tuple, str, dict]] = {}
    with ProcessPoolExecutor(tokens.WORKERS) as pool:
        roles = tokens.owners(paths, state, pool, roles=True)
        for path, part in zip(paths, pool.map(requests, paths)):
            role = "subagent" if tokens.is_helper(path) else roles[path] if roles[path] in ROLES else tokens.OTHER
            for key, r in part.items():
                rank = (role == "subagent", role == tokens.OTHER, r["pause"] == "first")  # a helper may carry a copy of its chat, a copy may have lost its beginning
                if key not in best or rank < best[key][0]:
                    best[key] = (rank, role, r)
    return [(role, r) for _, role, r in best.values() if since <= r["at"].astimezone().date() <= until]


def report(since: dt.date, until: dt.date, state: Path) -> dict:
    every = found(since, until, state)
    pauses, rewrites, spent = {}, {}, {}
    for role, r in every:
        big = r["again"] >= BIG
        add(pauses, (role, r["pause"]), [1, int(big), r["again"] if big else 0])
        add(spent, (role, r["model"]), [1, *r["n"]])
        if big:
            add(rewrites, (role, r["pause"], r["context"], r["why"]), [1, r["again"]])
    order = lambda key: [names.index(k) if k in names else k for k, names in zip(key, (ROLES, PAUSES, CONTEXTS, REASONS))]  # noqa: E731
    listed = lambda sums, names, by: [dict(zip(names, (*key, *n))) for key, n in sorted(sums.items(), key=lambda x: by(x[0]))]  # noqa: E731
    return {"since": since.isoformat(), "until": until.isoformat(), "written": sum(r["n"][1] + r["n"][2] for _, r in every),
            "pauses": listed(pauses, ("role", "pause", "requests", "rewrites", "rewritten"), order),
            "rewrites": listed(rewrites, ("role", "pause", "context", "reason", "cases", "rewritten"), order),
            "spent": listed(spent, ("role", "model", "requests", *SPENT), lambda key: (ROLES.index(key[0]), key[1]))}


def add(sums: dict, key: tuple, n: list[int]) -> None:
    sums[key] = [a + b for a, b in zip(sums.get(key, [0] * len(n)), n)]


def text(got: dict) -> str:
    """Three tables; share — of everything written to the cache in the period."""
    if not got["spent"]:
        return f"No tokens of Claude Code from {got['since']} to {got['until']}."

    def table(rows: list[dict], names: int, share: bool) -> str:
        if not rows:
            return "none"
        lines = [[*rows[0], *(["share"] if share else [])]]
        lines += [[*map(str, r.values()), *([f"{100 * r['rewritten'] / max(1, got['written']):.1f}%"] if share else [])] for r in rows]
        return tokens.aligned(lines, names)

    return "\n\n".join((
        f"{got['since']} … {got['until']}, Claude Code. Written to the cache: {got['written']}; share is of it. A rewrite is from {BIG} tokens; `first` is the first request of a chat: it writes, not rewrites.",
        "How long the chat was silent before a request:\n" + table(got["pauses"], 2, True),
        "Rewrites by the size of the context and the reason:\n" + table(got["rewrites"], 4, True),
        "All tokens:\n" + table(got["spent"], 2, False)))


def command(since: dt.date, until: dt.date, as_json: bool, state: Path) -> str:
    got = report(since, until, state)
    return json.dumps(got, indent=1) if as_json else text(got)
