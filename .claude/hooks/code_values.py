"""What a piece of Python plainly stands for, without running it: code_lines.py asks it. Not a hook itself.

A name may have been given several times, by a loop or by the calls of its function: then there are several values, and each is judged.
Work is counted: past BUDGET the rest is not known, a hook has seconds."""
from __future__ import annotations

import ast
import os
import re

from code_names import COMPREHENSIONS, MOST, Names, name_of

BUDGET, DEPTH = 150_000, 40
SAME = {"list", "sorted", "tuple", "set", "reversed", "iter"}  # of the same things
PATHS = {"Path", "PurePath", "PosixPath"}
ITSELF = {"str", "fspath", "expanduser", "expandvars", "abspath", "realpath", "normpath", "dedent"}
OWN = {"expanduser", "resolve", "absolute", "strip", "rstrip", "lstrip", "as_posix", "encode", "decode"}  # x.strip('/'): the word in brackets is not the value


def text(value) -> str:
    return value if isinstance(value, str) else "?"


def joined(parts: list[str]) -> str:
    return os.path.join(*parts) if parts else "?"


class Values(Names):
    """of(node) → the texts and lists of words it may stand for; "?" — a piece that is not known, [] or None in the list — nothing is known."""

    def __init__(self, tree, args: list[str]):
        super().__init__(tree)
        self.args, self.left, self.known, self.busy = args, BUDGET, {}, set()

    def of(self, node, frame=None, depth=0) -> list:
        key = (node, frame)
        if key in self.known:
            return self.known[key]
        if node is None or depth > DEPTH or self.left <= 0 or key in self.busy:
            return [None]
        self.left -= 1
        self.busy.add(key)
        out, seen = [], set()
        for value in self.work_out(node, frame, depth + 1):
            if (same := tuple(value) if isinstance(value, list) else value) not in seen:
                seen.add(same)
                out.append(value)
            if len(out) >= MOST:
                break
        self.busy.discard(key)
        self.left -= len(out)
        self.known[key] = out or [None]
        return self.known[key]

    def one(self, node, frame, depth) -> str:
        return next((v for v in self.of(node, frame, depth) if isinstance(v, str)), "?")

    def together(self, nodes, frame, depth) -> list[list]:
        """The values of several pieces side by side. All pairs only while they are few."""
        out = [[]]
        for node in nodes:
            more = self.of(node, frame, depth)
            if len(out) * len(more) > MOST:
                more = more[:max(1, MOST // len(out))]
            out = [[*row, v] for row in out for v in more]
        return out

    def words(self, nodes, frame, depth) -> list[list[str]]:
        """['git', *more, name]: a list inside the list is spread."""
        out = []
        for row in self.together([n.value if isinstance(n, ast.Starred) else n for n in nodes], frame, depth):
            words = []
            for node, value in zip(nodes, row):
                words += value if isinstance(node, ast.Starred) and isinstance(value, list) else [text(value)]
            out.append(words)
        return out

    def tables(self, node, depth) -> list:
        """The {…} this name stands for."""
        if isinstance(node, ast.Dict):
            return [node]
        return [t for _, _, value, each, pick in self.reaching(node) if value is not None and not each and not pick for t in self.tables(value, depth + 1)] if isinstance(node, ast.Name) and depth < DEPTH else []

    def elements(self, node, frame, depth, pick=()) -> list:
        """What a loop over this gives, one after another; pick — which part of each."""
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            out = []
            for one in node.elts:
                part = one
                for i in pick:
                    part = part.elts[i] if isinstance(part, (ast.Tuple, ast.List)) and i < len(part.elts) else None
                out += self.of(part, frame, depth)
            return out
        if isinstance(node, ast.Name) and pick:
            return [v for _, _, value, each, own in self.reaching(node) if value is not None and not each and not own for v in self.elements(value, frame, depth + 1, pick)] if depth < DEPTH else [None]
        if isinstance(node, ast.Call):
            called = name_of(node.func)
            if called in ("items", "values") and not node.args and (tables := self.tables(getattr(node.func, "value", None), depth)):
                part = pick[0] if called == "items" and pick else 1
                return [v for t in tables for one in (t.values if part else t.keys) for v in self.of(one, frame, depth)]
            if called == "enumerate" and node.args and pick:
                return self.elements(node.args[0], frame, depth, pick[1:]) if pick[0] else [None]
            if called == "zip" and pick and pick[0] < len(node.args):
                return self.elements(node.args[pick[0]], frame, depth, pick[1:])
            if called == "walk" and pick:
                return [v + "/**" for v in self.of(node.args[0] if node.args else getattr(node.func, "value", None), frame, depth) if isinstance(v, str)] if pick[0] == 0 else [None]
            if called in SAME and node.args and pick:
                return self.elements(node.args[0], frame, depth, pick)
        if pick:
            return [None]
        return [w for v in self.of(node, frame, depth) if isinstance(v, list) for w in v] or [None]

    def parameter(self, node, frame, depth) -> list | None:
        """The values the calls give to a parameter; None — it is not one."""
        function = self.scope(node)
        while function is not None:
            args = function.args
            names = [a.arg for a in (*args.posonlyargs, *args.args)]
            if node.id in names or node.id in [a.arg for a in args.kwonlyargs] or node.id == getattr(args.vararg, "arg", None):
                break
            if (function, node.id) in self.given:
                return None
            function = self.scope(function)
        if function is None:
            return None
        own = isinstance(self.up[function][0], ast.ClassDef) and not any(name_of(d) == "staticmethod" for d in getattr(function, "decorator_list", ()))
        names, out = names[1:] if own else names, []
        calls = [frame] if frame is not None and self.target_function(frame) is function else self.calls_of(function)
        defaults = {**dict(zip(names[::-1], args.defaults[::-1])), **{a.arg: d for a, d in zip(args.kwonlyargs, args.kw_defaults) if d}}
        for call in calls or [None]:
            given = {k.arg: k.value for k in call.keywords} if call else {}
            if call and node.id not in names and node.id not in given and node.id == getattr(args.vararg, "arg", None):
                out += self.words(call.args[len(names):], None, depth)
                continue
            place = names.index(node.id) if node.id in names else -1
            value = given.get(node.id) or (call.args[place] if call and 0 <= place < len(call.args) else defaults.get(node.id))
            out += self.of(value, None, depth)
        return out

    def work_out(self, node, frame, depth) -> list:
        if isinstance(node, ast.Constant):
            return [node.value if isinstance(node.value, str) else os.fsdecode(node.value) if isinstance(node.value, bytes) else None]
        if isinstance(node, ast.JoinedStr):
            return ["".join(map(text, row)) for row in self.together([p.value if isinstance(p, ast.FormattedValue) else p for p in node.values], frame, depth)]
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return self.words(node.elts, frame, depth)
        if isinstance(node, COMPREHENSIONS[:3]):
            return [[text(v) for v in self.of(node.elt, frame, depth)]]
        if isinstance(node, (ast.Starred, ast.Await)):
            return self.of(node.value, frame, depth)
        if isinstance(node, ast.IfExp):
            return self.of(node.body, frame, depth) + self.of(node.orelse, frame, depth)
        if isinstance(node, ast.BoolOp):
            return [v for one in node.values for v in self.of(one, frame, depth)]
        if isinstance(node, ast.NamedExpr):
            return self.of(node.value, frame, depth)
        if isinstance(node, ast.Name):
            return self.of_name(node, frame, depth)
        if isinstance(node, ast.AugAssign):
            before = ast.copy_location(ast.Name(node.target.id), node) if isinstance(node.target, ast.Name) else None
            if before is not None:
                self.up[before] = self.up[node]
            return [v for a in self.of(before, frame, depth) for b in self.of(node.value, frame, depth) for v in self.sum(node.op, a, b)]
        if isinstance(node, ast.BinOp):
            return [v for a, b in self.together([node.left, node.right], frame, depth) for v in self.sum(node.op, a, b)]
        if isinstance(node, ast.Subscript):
            on = name_of(node.value)
            if on == "environ":
                return [f"${{{self.one(node.slice, frame, depth)}}}"]
            index = getattr(node.slice, "value", None)
            if table := self.tables(node.value, depth):
                key = self.one(node.slice, frame, depth)
                return [v for t in table for k, one in zip(t.keys, t.values) if key == "?" or getattr(k, "value", key) == key for v in self.of(one, frame, depth)]
            if on == "argv":
                return [self.args[index - 1] if isinstance(index, int) and 0 < index <= len(self.args) else None]
            if isinstance(index, int):
                return [v[index] if isinstance(v, list) and -len(v) <= index < len(v) else None for v in self.of(node.value, frame, depth)]
            if isinstance(node.slice, ast.Slice) and on == "argv" and getattr(node.slice.lower, "value", None) == 1:
                return [list(self.args)]
            return [None]
        if isinstance(node, ast.Attribute):
            how = {"parent": os.path.dirname, "name": os.path.basename, "stem": lambda p: os.path.splitext(os.path.basename(p))[0]}.get(node.attr)
            return [how(os.path.expandvars(v)) if isinstance(v, str) else None for v in self.of(node.value, frame, depth)] if how else [None]
        return self.of_call(node, frame, depth) if isinstance(node, ast.Call) else [None]

    def of_name(self, node, frame, depth) -> list:
        out = []
        home = self.reaching(node)
        given = self.parameter(node, frame, depth) if not home or self.scope(node) is not None and self.scope(node) is not self.scope(home[0][1]) else None
        if given is not None:
            return given
        for _, _, value, each, pick in home:
            if each:
                out += self.elements(value, frame, depth, pick)
            elif pick:
                out += [v[pick[0]] if isinstance(v, list) and len(pick) == 1 and pick[0] < len(v) else None for v in self.of(value, frame, depth)]
            else:
                out += self.of(value, frame, depth)
        return out

    @staticmethod
    def sum(op, a, b) -> list:
        if isinstance(op, ast.Add):
            if isinstance(a, list) and isinstance(b, list):
                return [a + b]
            return [None if isinstance(a, list) or isinstance(b, list) or a is b is None else text(a) + text(b)]
        if isinstance(op, ast.Div):
            return [joined([a, text(b)]) if isinstance(a, str) else None]
        if isinstance(op, ast.Mod) and isinstance(a, str):
            more = iter(b if isinstance(b, list) else [text(b)])
            return [re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[sdrif]", lambda m: next(more, "?"), a)]
        return [None]

    def of_call(self, node, frame, depth) -> list:
        name, on = name_of(node.func), getattr(node.func, "value", None)
        if own := self.target_function(node):
            values = [own.body] if isinstance(own, ast.Lambda) else self.returns.get(own, [])
            return [v for one in values for v in self.of(one, node, depth)]
        first = node.args[0] if node.args else None
        texts = lambda one: [v for v in self.of(one, frame, depth) if isinstance(v, str)] if one is not None else []  # noqa: E731
        if name == "getenv" or name == "get" and name_of(on) == "environ":
            return [f"${{{v}}}" for v in texts(first)]
        if name == "home" and name_of(on) in PATHS:
            return ["~"]
        if name in ("glob", "iglob", "rglob"):
            base = texts(on)
            deep = "**/" if name == "rglob" else ""
            return [[joined([b, deep + m])] for b in base for m in texts(first)] or [[m] for m in texts(first)]
        if name == "iterdir":
            return [[b + "/*"] for b in texts(on)]
        if name in PATHS or name == "joinpath" or name == "join" and getattr(on, "attr", None) == "path":
            parts = [on, *node.args] if name == "joinpath" else node.args
            return [joined(row) for row in self.words(parts, frame, depth) if row and set(row) != {"?"}]
        if name == "join" and first is not None:
            return [a.join(b) for a in texts(on) for b in self.of(first, frame, depth) if isinstance(b, list)]
        if name in ("split", "splitlines"):  # shlex.split(line) and line.split()
            return [v.split() for v in (texts(on) if not node.args else texts(first) if name_of(on) == "shlex" or on is None else [])]
        if name == "format":
            row = [self.one(a, frame, depth) for a in node.args]
            named = {k.arg: self.one(k.value, frame, depth) for k in node.keywords}

            def put(value: str) -> str:
                more = iter(row)
                return re.sub(r"\{(\w*)[^{}]*\}", lambda m: named.get(m[1], "?") if not m[1].isdecimal() and m[1] else next(more, "?") if not m[1] else row[int(m[1])] if int(m[1]) < len(row) else "?", value)
            return [put(v) for v in texts(on)]
        if name in SAME and first is not None:
            return [v for v in self.of(first, frame, depth) if isinstance(v, list)]
        if name in OWN and not (name == "expanduser" and first is not None):
            chars = self.one(first, frame, depth) if first is not None and name.endswith("strip") else None
            return [getattr(v, name)(chars) if name.endswith("strip") and chars != "?" else v for v in texts(on)]
        if name in ITSELF:
            return texts(first) or texts(on)
        return [None]
