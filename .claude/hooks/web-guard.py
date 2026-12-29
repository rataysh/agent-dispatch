#!/usr/bin/env python3
"""PreToolUse(Bash|Monitor) hook — a researcher does not load pages of outside sites with curl or wget, only with tools/fetch.

Why: a request made by hand goes out before anybody has read robots.txt, with a signature of any kind, without a pause (three studies on 2026-12-26).
Refused: curl, wget and a few like them when an address in the command is outside, or when it is not seen which address it is ($URL, a list in a
file). Open: localhost and the private network, `curl --version`, everything that is not such a program: the built-in search and page reading, git, a
browser. Catches slips, not intent: a request from a program of its own (requests, urllib, fetch), also inside `python3 -c`, is not seen. Other roles pass.
"""
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hooklib  # noqa: E402
sys.path.insert(0, str(hooklib.HUB / "tools" / "fetch"))

# short options with a value; a long one takes the next word as its value unless it is on the list of PLAIN or the word is an address itself
VALUED = {"curl": "AbcCdDeEFHKmoPQrtTuUwxXyYz", "wget": "oaeitTwQPUlARDIXBO"}
VALUED["wget2"] = VALUED["wget"]
PLAIN = ("--silent", "--show-error", "--location", "--fail", "--fail-with-body", "--insecure", "--compressed", "--head", "--include", "--verbose", "--globoff", "--get",
         "--remote-name", "--remote-name-all", "--remote-header-name", "--ipv4", "--ipv6", "--http1.1", "--http2", "--no-progress-meter", "--progress-bar", "--no-buffer",
         "--quiet", "--no-verbose", "--spider", "--recursive", "--mirror", "--page-requisites", "--convert-links", "--no-parent", "--continue", "--no-check-certificate",
         "--content-disposition", "--server-response", "--timestamping", "--no-clobber")
LISTS = {"curl": ("K", "--config"), "wget": ("i", "--input-file"), "wget2": ("i", "--input-file")}  # addresses are in a file
OTHERS = ("http", "https", "xh", "aria2c", "lynx", "w3m")  # their words are of many kinds: only a whole address counts
ABOUT = ("--version", "-V", "--help", "-h", "--manual", "-M")
WHOLE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://")
UNCLEAR = "an address that is not seen in the command"


def addresses(name: str, args: list[str]) -> list[str]:
    """The words of curl or wget that are addresses; UNCLEAR for a list in a file."""
    out, i = [], 0
    while i < len(args):
        word, i = args[i], i + 1
        after = args[i] if i < len(args) else ""
        if word.startswith("--"):
            option, sep, value = word.partition("=")
            if option == LISTS[name][1]:
                out.append(UNCLEAR)
            if option == "--url":
                out.append(value if sep else after)
                i += not sep
            elif not sep and option not in PLAIN and after and not after.startswith("-") and not WHOLE.match(after):
                i += 1
        elif word.startswith("-") and len(word) > 1:
            at = next((n for n, letter in enumerate(word[1:], 1) if letter in VALUED[name]), None)
            if at and word[at] == LISTS[name][0]:
                out.append(UNCLEAR)
            i += at == len(word) - 1  # -sSLo file; in -ofile the value is in the word itself
        else:
            out.append(word)
    return out


def outside(word: str) -> bool:
    from addresses import is_local  # here: without that folder only a researcher's curl is refused, not every command of every agent
    try:
        parts = urlsplit(word if WHOLE.match(word) else f"http://{word}")
        return parts.scheme.lower() != "file" and not is_local(parts.hostname)
    except ValueError:
        return True


def decide(data: dict) -> str | None:
    if os.environ.get("UML_ROLE") != "research":
        return None
    for argv, _ in hooklib.bash_commands(hooklib.with_values(data)):
        name, args = os.path.basename(argv[0]), hooklib.no_redirects(argv[1:])
        if name in OTHERS:
            bad = next((a for a in args if WHOLE.match(a) and outside(a)), None)
        elif name in VALUED and not (args and all(a in ABOUT for a in args[:1])):
            found = addresses(name, args)
            bad = UNCLEAR if not found else next((a for a in found if a == UNCLEAR or outside(a)), None)
        else:
            continue
        if bad:
            return (f"{name}: {bad[:200]}: a researcher loads pages of outside sites only with the command that reads robots.txt first, signs honestly and keeps the list of "
                    'sources: python3 "$UML_HUB/tools/fetch/fetch.py" <address>… (--text prints the words of the page). It answers "forbidden" or "refused" — do not go '
                    "round it, say so in the report. localhost and the private network are open to curl, with the address written in the command")
    return None


if __name__ == "__main__":
    sys.exit(hooklib.run_hook("web-guard", decide))
