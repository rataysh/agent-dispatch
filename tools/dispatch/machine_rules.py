"""The table of rules of machine.py: the shipped machine.json and, over it, the person's own `<state>/machine.json`.

A value of the wrong kind is not taken: the shipped one stays, and `wrong` says so. A broken file never stops work.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

FILE = "machine.json"
SHIPPED = Path(__file__).resolve().parent / FILE
WORDS = ("go", "wait")


def fits(new, old) -> bool:
    if isinstance(old, str):
        return new in WORDS
    if isinstance(old, list):
        return isinstance(new, list) and all(isinstance(x, str) and x.strip() for x in new)
    return isinstance(new, (int, float)) and not isinstance(new, bool) and 0 <= new < 1e6


def laid(base: dict, over: dict, wrong: list[str], at: str = "") -> dict:
    for key, value in over.items():
        if key == "about" and not at:
            continue
        name = at + str(key)
        if key not in base:
            wrong.append(f"{name}: no such rule")
        elif isinstance(base[key], dict):
            laid(base[key], value, wrong, name + ".") if isinstance(value, dict) else wrong.append(f"{name}: a group of rules is needed")
        elif fits(value, base[key]):
            base[key] = value
        else:
            wrong.append(f"{name}: {json.dumps(value, ensure_ascii=False)} does not fit, {json.dumps(base[key])} is used")
    return base


def own(state: Path) -> tuple[dict, list[str]]:
    """(the person's rules, what is wrong with the file)."""
    try:
        data = json.loads((state / FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, []
    except (OSError, ValueError) as e:
        return {}, [f"{state / FILE} is not read, the shipped rules are used: {e}"]
    return (data, []) if isinstance(data, dict) else ({}, [f"{state / FILE}: an object is needed, the shipped rules are used"])


def load(state: Path) -> dict:
    """The rules and `wrong`, a list of remarks."""
    rules = json.loads(SHIPPED.read_text(encoding="utf-8"))
    mine, wrong = own(state)
    return {**laid(rules, mine, wrong), "wrong": wrong}


def change(state: Path, pairs: list[str]) -> list[str]:
    """`heat.hot.agent=go wait_minutes=20`: all of them or none; `name=` — back to the shipped one. What is wrong."""
    mine, wrong = own(state)
    mine = copy.deepcopy(mine)
    for pair in pairs:
        name, eq, text = pair.partition("=")
        *groups, key = name.split(".")
        at = mine
        for group in groups:
            at = at.setdefault(group, {})
            if not isinstance(at, dict):
                return [f"{name}: no such rule"]
        if not eq:
            return [f"{pair}: write it as name=value"]
        if text:
            try:
                at[key] = json.loads(text)
            except ValueError:
                at[key] = text
        else:
            at.pop(key, None)
    if wrong or laid(json.loads(SHIPPED.read_text(encoding="utf-8")), mine, wrong) and wrong:
        return wrong
    tmp = state / f".{FILE}.{os.getpid()}"
    tmp.write_text(json.dumps(mine, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(state / FILE)
    return []
