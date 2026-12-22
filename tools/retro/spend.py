"""Cost of chats (subagents included) and tasks that went well."""
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from statistics import median

import chats
import moments
import signs

RUN = re.compile(r"-([a-z][a-z\-]*?)-\d{4}-\d{6}")
DELIVER = re.compile(r"dispatch[\"']?\s+merge\b|\bgit\b[^\n;&|]*\bpush\b")
REFUSED, OWNER_CHAT = signs.SPEECH.work_refused, "owner's chat"


@dataclass
class Spend:
    root: str
    key: str
    project: str
    title: str
    file: str
    line: int
    steps: int
    minutes: float
    new: int
    reread: int
    out: int
    subs: int
    errors: int
    start: float
    done: object = None         # the Call that delivered the work
    bothered: bool = False      # the owner or the dispatcher sent the work back

    @property
    def cost(self):
        return self.new + self.out


def run_of(folder):
    """The dispatcher run by the folder of its copy: <copies folder>-<project>-<MMDD>-<HHMMSS>."""
    name, copies = os.path.basename(folder), chats.folder_name(chats.workshop.copies_dir())
    return RUN.match(name[len(copies):]) if name.startswith(copies) else None


def group_spend(found):
    by_root = defaultdict(list)
    for c in found:
        by_root[c.root].append(c)
    out = []
    for root, group in by_root.items():
        main = next((c for c in group if not c.sub), group[0])
        calls = {c.key: moments.calls_of(c) for c in group}
        mine = calls[main.key]
        tok = [c.tokens() for c in group]
        first = next((e for e in main.events if e.kind in ("owner", "dispatcher")), None)
        m = run_of(main.folder)
        errors = sum(1 for cs in calls.values() for x in cs if x.error and signs.error_line(x.out))
        done = next((x for x in reversed(mine) if x.name == "Bash" and not x.error
                     and DELIVER.search(signs.strip_heredocs(x.text)) and not re.search(rf"(?i)rejected|refused|{signs.SPEECH.any('work_refused')}", x.out)), None)
        at = main.events[0] if main.events else None
        out.append(Spend(
            root, main.key, m.group(1) if m else OWNER_CHAT,
            "brief " + m.group(0)[1:] if main.lead and m else (first.text if first else "no words of the owner"),
            main.file, at.line if at else 1, sum(len(c.usage) for c in group),
            moments.worked(main, 0, len(main.events) - 1) / 60 if main.events else 0,
            sum(t["new"] for t in tok), sum(t["reread"] for t in tok), sum(t["out"] for t in tok),
            len(group) - 1, errors, at.ts if at else 0, done,
            bool(moments.corrections([main])) or any(e.kind == "dispatcher" and REFUSED.search(e.text[:400]) for e in main.events)))
    return sorted(out, key=lambda s: -s.cost)


def good(spends, least=10):
    """Delivered, never sent back, cheaper than similar ones (the same project; too few of them — all runs)."""
    runs = [s for s in spends if s.project != OWNER_CHAT and s.steps >= least]
    out = []
    for s in runs:
        same = [x.cost for x in runs if x.project == s.project and x is not s]
        base = same if len(same) >= 2 else [x.cost for x in runs if x is not s]
        if s.done and not s.bothered and base and s.cost <= 0.8 * median(base):
            out.append((s.cost / median(base), s, len(base), "in the same project" if base is same else "in all projects"))
    return sorted(out, key=lambda x: x[0])
