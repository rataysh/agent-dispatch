"""Moments: errors, series, refusals, waiting, manual work, corrections by the owner."""
import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

import signs

ASKS = {"AskUserQuestion", "ExitPlanMode"}
DELEGATES = {"Agent", "Task", "Workflow", "SubagentHandback"}
WAIT_MIN = 120          # s: shorter is not waiting
QUIET = 300             # s: a longer pause means the person left or the machine slept; not a loss
LIMIT = 600             # s: the ceiling of one command, 10 minutes


@dataclass
class Call:
    chat: object
    i: int              # position in chat.events
    line: int
    start: float
    end: float
    name: str
    text: str
    out: str = ""
    error: bool = False
    timeout: bool = False

    @property
    def took(self):
        return max(0.0, self.end - self.start)

    @property
    def prog(self):
        return signs.program(self.text) if self.name == "Bash" else self.name


@dataclass
class Place:
    chat: object
    line: int
    ts: float
    quote: str
    lost: float = 0.0
    after: str = ""


@dataclass
class Moment:
    kind: str
    title: str
    places: list = field(default_factory=list)
    weight: float = 1.0
    note: str = ""

    @property
    def lost(self):
        return sum(p.lost for p in self.places)

    @property
    def chats(self):
        return len({p.chat.root for p in self.places})

    @property
    def score(self):
        return self.weight * self.lost / 60 * (1 + math.log2(max(1, self.chats)))


def calls_of(chat):
    start, out = {}, []
    for i, e in enumerate(chat.events):
        if e.kind == "call":
            start[e.id] = (i, e)
        elif e.kind == "result" and e.id in start:
            at, c = start.pop(e.id)
            out.append(Call(chat, at, c.line, c.ts, e.ts, c.name, c.text, e.text, e.error, e.timeout))
    return sorted(out, key=lambda c: (c.start, c.i))


def worked(chat, a, b):
    """Working seconds between events a and b: without waiting for the person and without long pauses."""
    total, open_calls = 0.0, {}
    for prev, cur in zip(chat.events[a:b], chat.events[a + 1:b + 1]):
        if prev.kind == "call":
            open_calls[prev.id] = prev.name
        elif prev.kind == "result":
            open_calls.pop(prev.id, None)
        if cur.kind in ("owner", "dispatcher") or ASKS & set(open_calls.values()):
            continue
        gap = cur.ts - prev.ts
        if gap > 0 and (gap <= QUIET or open_calls):
            total += min(gap, 3600)
    return total


def recovery(calls, k):
    """Time from an error to the first success of the same thing; no success in sight — only the call itself."""
    bad = calls[k]
    for c in calls[k + 1:k + 9]:
        if c.start - bad.end > 900:
            break
        if c.name == bad.name and c.prog == bad.prog and not c.error:
            return max(0.0, worked(bad.chat, bad.i, c.i)), c
    nxt = calls[k + 1] if k + 1 < len(calls) else None
    return bad.took, nxt


def after_text(call):
    return f"{call.name}: {call.text}" if call else "nothing, the turn ended"


def series(calls):
    """Three or more errors of the same thing in a row (≤ 5 other calls between them)."""
    found, used = [], set()
    for k, c in enumerate(calls):
        if not c.error or k in used or signs.denial(c.out) or signs.rejected(c.out) or signs.NOISE.match(c.out):
            continue
        run, last = [k], k
        for j in range(k + 1, len(calls)):
            if j - last > 6 or calls[j].start - calls[last].end > 1200:
                break
            n = calls[j]
            if n.error and n.name == c.name and n.prog == c.prog and not signs.denial(n.out):
                run.append(j)
                last = j
        if len(run) >= 3:
            used |= set(run)
            found.append(run)
    return found, used


def failures(all_calls):
    errors, denied, runs = defaultdict(list), defaultdict(list), []
    for calls in all_calls.values():
        found, used = series(calls)
        for run in found:
            first, last = calls[run[0]], calls[run[-1]]
            texts = Counter(signs.normal(signs.error_line(calls[j].out)) for j in run)
            places = [Place(calls[j].chat, calls[j].line, calls[j].start, signs.error_line(calls[j].out) or calls[j].text)
                      for j in run]
            places[0].lost = worked(first.chat, first.i, last.i) + last.took
            runs.append(Moment("series", f"{len(run)} errors in a row: {first.prog}", places, 1.0,
                               "; ".join(t for t, _ in texts.most_common(2) if t)))
        for k, c in enumerate(calls):
            if not c.error or signs.NOISE.match(c.out) or signs.rejected(c.out):
                continue
            no = signs.denial(c.out)
            if no:
                lost, nxt = recovery(calls, k)
                denied[no[:2]].append(Place(c.chat, c.line, c.start, no[2], max(lost, 15), after_text(nxt)))
                continue
            line = signs.error_line(c.out)
            if not line:                # grep found nothing: not an error
                continue
            lost, nxt = (0.0, None) if k in used else recovery(calls, k)
            key = (c.prog if c.name == "Bash" else c.name, signs.normal(line, 70))
            errors[key].append(Place(c.chat, c.line, c.start, line, lost, after_text(nxt)))
    out = [Moment("error", f"{prog}: {text}", places) for (prog, text), places in errors.items()]
    out += [Moment("refusal", f"{kind} \"{name}\"", places) for (kind, name), places in denied.items()]
    return out + runs


def stops(chats):
    groups = defaultdict(list)
    for chat in chats:
        for i, e in enumerate(chat.events):
            name = signs.stop_hook(e.name, e.text) if e.kind == "stop" else None
            if not name:
                continue
            # the price of a refusal ends with the first thing done after it; then the agent may be busy with something new
            end = next((j for j in range(i + 1, len(chat.events))
                        if chat.events[j].kind in ("result", "stop", "owner", "dispatcher")), len(chat.events) - 1)
            nxt = next((x for x in chat.events[i + 1:end + 1] if x.kind in ("call", "say")), None)
            groups[name].append(Place(chat, e.line, e.ts, e.text, worked(chat, i, end),
                                      f"{nxt.name or 'answer'}: {nxt.text}" if nxt else ""))
    return [Moment("refusal", f"hook at the end of a turn \"{n}\"", p) for n, p in groups.items()]


def waits(all_calls):
    """Long calls. Parallel calls wait for the longest of them: the time is counted once."""
    groups = defaultdict(list)
    for calls in all_calls.values():
        long = [c for c in calls if c.took >= WAIT_MIN and c.name not in ASKS | DELEGATES]
        long.sort(key=lambda c: (c.name != "Bash", -c.took))
        kept = []
        for c in long:
            if any(min(c.end, k.end) - max(c.start, k.start) > 0.5 * c.took for k in kept):
                continue
            kept.append(c)
            own = signs.waits(c.text) if c.name == "Bash" else None
            why, what = (("did not fit into the time limit", c.prog) if c.timeout or c.took >= LIMIT or signs.TIMED_OUT.search(c.out[:400]) else
                         own if own else
                         ("waited", "for events") if c.name in ("Poll", "Monitor", "TaskOutput") else ("long work", c.prog))
            groups[(why, what)].append(Place(c.chat, c.line, c.start, c.text, c.took))
    out = []
    for (why, prog), places in groups.items():
        # long recording or building is mostly useful work: it weighs less than waiting and hanging
        out.append(Moment("wait", f"{why}: {prog}", places, {"long work": 0.3, "work under a shared lock": 0.6}.get(why, 1.0),
                          f"the longest call {max(p.lost for p in places):.0f} s"))
    return out


SKIP_LINE = re.compile(r"^(?:#|//|\*|\||>|- |import |from |Co-Authored-By|git (?:add|commit|status|push|fetch)|cd |EOF|E$)|Generated with|sys\.path\.insert|createElement")


def topic(line):
    """Rare words of a line: they show that two different lines are about one thing (chromium, playwright, EPIC)."""
    return {w for w in re.findall(r"[^\W\d_]{6,}", line)} - {
        "require", "process", "import", "return", "function", "console", "replace", "assert", "window", "Object", "length"}


def handmade(all_calls, least=3):
    """The same long command lines in different chats: a script waiting to be written."""
    lines = defaultdict(list)
    for calls in all_calls.values():
        for c in calls:
            if c.name != "Bash" or len(c.text) < 80:
                continue
            for raw in {signs.normal(x, 160) for x in signs.without_sources(c.text).splitlines() if len(x.strip()) >= 40}:
                if len(raw) >= 35 and not SKIP_LINE.search(raw):
                    lines[raw].append(c)
    common = [(len({c.chat.root for c in cs}), raw, cs) for raw, cs in lines.items()]
    common = sorted((x for x in common if x[0] >= least), key=lambda x: (-x[0], -len(x[2]), x[1]))
    clusters = []
    for _, raw, cs in common:
        ids = {id(c) for c in cs}
        roots, words = {c.chat.root for c in cs}, topic(raw)
        home = next((k for k in clusters if len(ids & k[1]) >= 0.4 * min(len(ids), len(k[1]))
                     or (words & topic(k[0]) and len(roots & {c.chat.root for c in k[2].values()}) >= 0.5 * len(roots))), None)
        if home:
            home[1] |= ids
            home[2].update({id(c): c for c in cs})
        else:
            clusters.append([raw, ids, {id(c): c for c in cs}])
    out = []
    for raw, _, by_id in clusters:
        places = []
        for c in sorted(by_id.values(), key=lambda c: c.start):
            before = c.start - c.chat.events[c.i - 1].ts if c.i else 0
            places.append(Place(c.chat, c.line, c.start, c.text, min(max(before, 0), 120) + min(c.took, 120)))
        out.append(Moment("manual work", raw, places, 0.5, f"commands with this line: {len(places)}"))
    return out


def corrections(chats):
    """The owner is displeased, repeats a request or stopped the agent. The price is the work since their previous message."""
    out = []
    for chat in chats:
        said, last, stopped = [], None, False
        for i, e in enumerate(chat.events):
            if e.kind == "interrupt" or (e.kind == "result" and e.error and signs.rejected(e.text)):
                stopped = True
            if e.kind != "owner":
                continue
            level = signs.displeasure(e.text)
            again = any(signs.same_request(e.text, old) for old in said[-6:])
            if last is not None and (level >= 2 or again or (stopped and level)):
                why = [w for w, on in (("is displeased", level >= 2), ("repeats a request", again), ("stopped the agent", stopped)) if on]
                lost = min(worked(chat, last, i), 3600)
                out.append(Moment("correction", "the owner " + ", ".join(why),
                                  [Place(chat, e.line, e.ts, e.text, max(lost, 60 * (1 + level)))], 1.0 + 0.5 * min(level, 4)))
            said.append(e.text)
            last, stopped = i, False
    return out


def find(chats):
    all_calls = {c.key: calls_of(c) for c in chats}
    return failures(all_calls) + stops(chats) + waits(all_calls) + handmade(all_calls) + corrections(chats)
