#!/usr/bin/env python3
"""All tests of the repository: every file in a process of its own, several at a time, one honest answer.

    run.py [--jobs 5] [--timeout 900] [folder or file…]

A chain `find … | xargs … && true`, or a pipe into `tail`, twice showed green for a red run. Here the code is 0 only when every file ended with 0 and
ran at least one test; no test files at all is an error too. What failed is printed whole, and its files are named in the last line.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

PLACES = (".claude/hooks/test_*.py", "stacks/*/hooks/**/test_*.py", "stacks/*/tools/**/test_*.py", "tools/**/test_*.py")
RAN = re.compile(r"^Ran (\d+) tests? in ", re.M)
SKIPPED = ("testdata", "node_modules", "__pycache__")


def found(root: Path, only: list[str]) -> list[Path]:
    files = sorted({p for place in PLACES for p in root.glob(place) if p.is_file() and not set(SKIPPED) & set(p.relative_to(root).parts)})
    wanted = [(root / o).resolve() for o in only]
    return [p for p in files if not wanted or any(w == p.resolve() or w in p.resolve().parents for w in wanted)]


def one(root: Path, path: Path, timeout: float) -> tuple[Path, int, float, str]:
    """(file, how many tests ran; 0 — it failed, seconds, its output)."""
    began = time.monotonic()
    p = subprocess.Popen([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(path.parent), "-p", path.name], cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
    try:
        said, code = p.communicate(timeout=timeout)[0], p.returncode
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)  # the group is its own: nobody else's process is in it
        said, code = p.communicate()[0] + f"\nnot finished in {timeout:g} s, stopped", 1
    ran = sum(map(int, RAN.findall(said)))
    if code == 0 and not ran:
        said += "\nno test was run"
    return path, ran if code == 0 else 0, time.monotonic() - began, said + (f"\nexit code {code}" if code else "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("only", nargs="*")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=900, help="seconds for one file")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2], help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    files = found(args.root, args.only)
    if not files:
        print("FAILED: no test files found")
        return 1
    began, bad, total, slow = time.monotonic(), [], 0, []
    with ThreadPoolExecutor(max(1, args.jobs)) as pool:
        for path, ran, took, said in pool.map(lambda p: one(args.root, p, args.timeout), files):
            name = path.relative_to(args.root).as_posix()
            total += ran
            slow.append((took, name))
            if not ran:
                bad.append(name)
                print(f"==== {name}\n{said.strip()}\n", flush=True)
    print(f"{time.monotonic() - began:.0f} s; the longest: {', '.join(f'{n} {t:.0f} s' for t, n in sorted(slow, reverse=True)[:3])}")
    print(f"FAILED: {', '.join(bad)}" if bad else f"passed: {len(files)} files, {total} tests")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
