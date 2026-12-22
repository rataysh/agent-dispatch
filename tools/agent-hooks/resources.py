#!/usr/bin/env python3
"""Can the machine take one more agent? ``resources.py check [--path P]`` → one line, exit 0/1.

Called by ``dispatch start`` before a new copy and agent (tools/dispatch/CONTRACT.md).
- free disk at ``--path`` (default: the hub root): below ``UML_DISK_MIN_GB`` (15) — refuse,
  below ``UML_DISK_WARN_GB`` (40) — warning;
- load average for 1 min per CPU core: above ``UML_LOAD_MAX`` (2.0) — refuse, above
  ``UML_LOAD_WARN`` (1.0) — warning.
Output: ``ok: …``, ``warn: …`` (exit 0) or ``refuse: …`` (exit 1). Bad threshold → exit 2.
"""
import argparse
import os
from pathlib import Path
import shutil
import sys

HUB = Path(__file__).resolve().parents[2]
DEFAULTS = {"UML_DISK_MIN_GB": 15.0, "UML_DISK_WARN_GB": 40.0, "UML_LOAD_MAX": 2.0, "UML_LOAD_WARN": 1.0}


def thresholds(env) -> dict:
    out = {}
    for key, value in DEFAULTS.items():
        raw = env.get(key)
        out[key] = float(raw) if raw not in (None, "") else value
    return out


def verdict(free_gb: float, load: float, cores: int, limits: dict) -> tuple[int, str]:
    per_core = load / max(cores, 1)
    facts = f"disk {free_gb:.0f} GB free, load {per_core:.2f} per core ({cores} cores)"
    refuse, warn = [], []
    if free_gb < limits["UML_DISK_MIN_GB"]:
        refuse.append(f"less than {limits['UML_DISK_MIN_GB']:g} GB of disk")
    elif free_gb < limits["UML_DISK_WARN_GB"]:
        warn.append(f"less than {limits['UML_DISK_WARN_GB']:g} GB of disk")
    if per_core > limits["UML_LOAD_MAX"]:
        refuse.append(f"load above {limits['UML_LOAD_MAX']:g} per core")
    elif per_core > limits["UML_LOAD_WARN"]:
        warn.append(f"load above {limits['UML_LOAD_WARN']:g} per core")
    if refuse:
        return 1, f"refuse: {'; '.join(refuse + warn)} — {facts}"
    if warn:
        return 0, f"warn: {'; '.join(warn)} — {facts}"
    return 0, f"ok: {facts}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("check", help="one line ok/warn/refuse, exit code 0/1")
    check.add_argument("--path", default=str(HUB))
    args = parser.parse_args(argv)
    try:
        limits = thresholds(os.environ)
    except ValueError as err:
        print(f"error: a threshold is not a number: {err}", file=sys.stderr)
        return 2
    free_gb = shutil.disk_usage(args.path).free / 1e9
    try:
        load = os.getloadavg()[0]
    except OSError:
        load = 0.0
    code, line = verdict(free_gb, load, os.cpu_count() or 1, limits)
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main())
