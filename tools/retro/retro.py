#!/usr/bin/env python3
"""Review of the workshop's chats: where agents lost time and what went well. No AI, no network; chats are only read.

retro.py scan [--days 7 | --since 2026-12-11 [--until …]]   marked moments, the biggest losses first
retro.py show 1a2b3c4d:883 1a2b3c4d/a14b8033:12             what is around the marked places (up to 25 per call)
retro.py cost [<session id>]                                how many tokens a chat cost (no id — the current one)
retro.py page report.json out.html                          the page for the owner from the agent's review
"""
import argparse
import os
import sys
import time
from datetime import datetime

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import chats as ch          # noqa: E402
import fixes as fx          # noqa: E402
import moments              # noqa: E402
import page                 # noqa: E402
import report               # noqa: E402
import spend                # noqa: E402
from redact import quote    # noqa: E402

BASE = os.path.expanduser("~/.claude/projects")
MAX_PLACES = 25


def day(value):
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{value}: a date YYYY-MM-DD is needed") from None


def scan(args):
    until = args.until or time.time()
    since = args.since or until - args.days * 86400
    here = os.environ.get("CLAUDE_CODE_SESSION_ID")
    found_chats = ch.load(args.base, since, until, skip={here} if here and not args.include_self else (), of_codex=args.codex)
    if not found_chats:
        print("No chats of the workshop in this period.")
        return 1
    found = moments.find(found_chats)
    spends = spend.group_spend(found_chats)
    past = [(f[0], *fx.check(f, found)) for f in fx.read(args.fixes or fx.path())]
    print(report.build(found_chats, found, spends, spend.good(spends), past, since, until, args.max_chars))
    return 0


def find_file(base, key, of_codex=None):
    root, _, sub = key.partition("/")
    hits = [(folder, p) for folder, p in ch.chat_files(base, of_codex) if ch.chat_key(p, folder)[0] == f"{root}/{sub}".rstrip("/")]
    return max(hits, key=lambda x: os.path.getmtime(x[1])) if hits else None


def show(args):
    if len(args.places) > MAX_PLACES:
        print(f"No more than {MAX_PLACES} places per call: pick the main ones.", file=sys.stderr)
        return 2
    code = 0
    for place in args.places:
        key, _, no = place.rpartition(":")
        hit = find_file(args.base, key, args.codex) if no.isdigit() else None
        if not hit:
            print(f"{place}: no such chat (the format is 1a2b3c4d:883)", file=sys.stderr)
            code = 1
            continue
        chat = ch.load_chat(*hit, 0, float("inf"), set(), {}, ch.copies_names())
        near = min(range(len(chat.events)), key=lambda i: abs(chat.events[i].line - int(no)), default=None)
        if near is None:
            continue
        print(f"### {place} · {report.when(chat.events[near].ts)} · {quote(chat.file, 400)}")
        around = list(range(max(0, near - args.around), min(len(chat.events), near + args.around + 1)))
        calls = {e.id for e in chat.events if e.kind == "call" and e.line == int(no)}
        # the result of the marked call is always needed, even when parallel calls put it far away
        around += [i for i, e in enumerate(chat.events) if e.kind == "result" and e.id in calls and i not in around]
        for e in (chat.events[i] for i in around):
            mark = "▶" if e.line == int(no) else " "
            fail = " ERROR" if e.error else ""
            label = e.name.rsplit("/", 1)[-1].strip('"') if e.name else ""
            print(f"{mark} {e.line} {datetime.fromtimestamp(e.ts):%H:%M:%S} {e.kind} {label}{fail}: "
                  f"{quote(e.text, 900 if mark == '▶' else 350)}")
        print()
    return code


def cost(args):
    sid = args.session or os.environ.get("CLAUDE_CODE_SESSION_ID") or ""
    total, billed, files = {"new": 0, "reread": 0, "out": 0}, {}, 0
    for folder, path in ch.chat_files(args.base, args.codex):
        if sid and ch.chat_key(path, folder)[1].startswith(sid):
            files += 1
            for k, v in ch.load_chat(folder, path, 0, float("inf"), set(), billed).tokens().items():
                total[k] += v
    if not files:
        print("Session not found: give its id.", file=sys.stderr)
        return 1
    print(f"new {report.short(total['new'])} · reread {report.short(total['reread'])} · output {report.short(total['out'])}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", default=BASE, help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--days", type=float, default=7)
    s.add_argument("--since", type=day)
    s.add_argument("--until", type=day)
    s.add_argument("--max-chars", type=int, default=24000)
    s.add_argument("--fixes", help=argparse.SUPPRESS)
    s.add_argument("--include-self", action="store_true", help="do not skip the current chat")
    s.set_defaults(run=scan)
    s = sub.add_parser("show")
    s.add_argument("places", nargs="+")
    s.add_argument("--around", type=int, default=3)
    s.set_defaults(run=show)
    s = sub.add_parser("cost")
    s.add_argument("session", nargs="?")
    s.set_defaults(run=cost)
    s = sub.add_parser("page")
    s.add_argument("source")
    s.add_argument("target")
    s.set_defaults(run=lambda a: page.main(a.source, a.target))
    args = ap.parse_args(argv)
    args.codex = ch.codex.HOME if args.base == BASE else None  # tests have chats of their own
    try:
        return args.run(args)
    except ValueError as err:
        print(err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
