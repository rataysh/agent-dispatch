"""What the helpers (subagents) of a chat have spent: one line for the run's report. Only the figure, no limit: whether they were worth it is not measured."""
from __future__ import annotations

import json
from pathlib import Path

KINDS = {"input_tokens": "new", "cache_creation_input_tokens": "new", "cache_read_input_tokens": "reread", "output_tokens": "out"}


def spent(files) -> dict[str, int]:
    """Tokens of these chats. One answer of the model takes several lines with the same id: the largest is taken, not the sum."""
    answers: dict[str, dict[str, int]] = {}
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for no, line in enumerate(f):
                    if '"usage"' not in line:
                        continue
                    try:
                        msg = json.loads(line).get("message")
                    except (ValueError, AttributeError):
                        continue
                    if not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                        continue
                    mine = dict.fromkeys(("new", "reread", "out"), 0)
                    for key, kind in KINDS.items():
                        mine[kind] += msg["usage"].get(key) or 0
                    old = answers.setdefault(msg.get("id") or f"{path}:{no}", mine)
                    answers[msg.get("id") or f"{path}:{no}"] = {k: max(old[k], v) for k, v in mine.items()}
        except OSError:
            continue
    return {k: sum(a[k] for a in answers.values()) for k in ("new", "reread", "out")}


def short(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(n)


def line(transcript) -> str:
    """transcript — the chat's file; the helpers' are in the folder of the same name beside it. No helpers — an empty line."""
    if not isinstance(transcript, str) or not transcript.endswith(".jsonl"):
        return ""
    files = sorted(Path(transcript[:-6]).glob("subagents/**/*.jsonl"))
    if not files:
        return ""
    own, theirs = spent([transcript]), spent(files)
    fresh = [t["new"] + t["out"] for t in (own, theirs)]
    return (f"Helpers: {len(files)} · tokens: new {short(theirs['new'])}, reread {short(theirs['reread'])}, output {short(theirs['out'])}"
            + (f" · {100 * fresh[1] // sum(fresh)}% of the whole chat's new and output" if sum(fresh) else ""))
