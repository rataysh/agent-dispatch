"""Where the names of a piece of Python got their values: assignments, loops, calls of its own functions. code_values.py works them out. Not a hook itself."""
from __future__ import annotations

import ast

MOST = 300
SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
LOOPS = (ast.For, ast.AsyncFor, ast.While)
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


def name_of(node) -> str | None:
    """run of subprocess.run and of run."""
    return getattr(node, "attr", None) or getattr(node, "id", None)


def end(node) -> tuple[int, int]:
    return node.end_lineno, node.end_col_offset


def start(node) -> tuple[int, int]:
    return node.lineno, node.col_offset


class Names:
    """up: node → (its parent, the part of it); given: (function or None, name) → [(where, node, value, is it a loop, which part)]."""

    def __init__(self, tree):
        self.up, self.given, self.functions, self.calls, self.returns = {}, {}, {}, {}, {}
        nodes = list(ast.walk(tree))
        for node in nodes:
            for field, child in ast.iter_fields(node):
                for one in child if isinstance(child, list) else [child]:
                    if isinstance(one, ast.AST):
                        self.up[one] = (node, field)
        self.shared = {(self.scope(n), name) for n in nodes if isinstance(n, ast.Global) for name in n.names}
        for node in nodes:
            if isinstance(node, SCOPES[:2]):
                self.functions.setdefault(node.name, []).append(node)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    self.bind(target, node, node.value, end(node))
                    if isinstance(node.value, ast.Lambda) and isinstance(target, ast.Name):
                        self.functions.setdefault(target.id, []).append(node.value)
            elif isinstance(node, (ast.AnnAssign, ast.NamedExpr, ast.AugAssign)) and node.value:
                self.bind(node.target, node, node if isinstance(node, ast.AugAssign) else node.value, end(node))
            elif isinstance(node, LOOPS[:2]):
                self.bind(node.target, node, node.iter, end(node.iter), each=True)
            elif isinstance(node, ast.comprehension):
                self.bind(node.target, node, node.iter, (0, 0), each=True)
            elif isinstance(node, ast.withitem) and node.optional_vars:
                self.bind(node.optional_vars, node.context_expr, None, end(node.context_expr))
            elif isinstance(node, ast.Return) and node.value:
                self.returns.setdefault(self.scope(node), []).append(node.value)
            elif isinstance(node, ast.Call):
                self.calls.setdefault(name_of(node.func), []).append(node)
        for places in self.given.values():
            places.sort(key=lambda p: p[0])

    def scope(self, node):
        """The function this stands in; None — the module."""
        while node in self.up:
            node = self.up[node][0]
            if isinstance(node, SCOPES):
                return node
        return None

    def bind(self, target, node, value, at, each=False, pick=()):
        if isinstance(target, (ast.Tuple, ast.List)):
            for i, one in enumerate(target.elts):
                self.bind(one, node, value, at, each, (*pick, i))
        elif isinstance(target, ast.Name):
            home = self.up[node][0] if isinstance(node, ast.comprehension) else self.scope(node)
            if (home, target.id) in self.shared:
                home = None
            self.given.setdefault((home, target.id), []).append((at, node, value, each, pick))

    def blocks(self, node) -> list:
        """[(if, for, while, try…, the part of it)] round a node, from the outside in."""
        out = []
        while node in self.up:
            parent, field = self.up[node]
            if isinstance(parent, SCOPES):
                break
            if isinstance(parent, (ast.If, ast.Try, *LOOPS, ast.IfExp, ast.ExceptHandler)) or type(parent).__name__ in ("match_case", "TryStar"):
                out.append((parent, field))
            node = parent
        return out[::-1]

    def target_function(self, call):
        """The function of this very code that a call means."""
        method = isinstance(call.func, ast.Attribute)
        return next((f for f in self.functions.get(name_of(call.func), ()) if isinstance(self.up[f][0], ast.ClassDef) == method), None)

    def calls_of(self, function) -> list:
        """Where a function of this code is called."""
        name = getattr(function, "name", None)
        if name is None:
            parent = self.up[function][0]
            name = parent.targets[0].id if isinstance(parent, ast.Assign) and isinstance(parent.targets[0], ast.Name) else None
        return [c for c in self.calls.get(name, ()) if self.target_function(c) is function][:MOST] if name else []

    def frames(self, node) -> list:
        """The calls that bring a value to this place; [None] — it depends on none."""
        function = self.scope(node)
        return (self.calls_of(function) or [None]) if function is not None and (function.args.args or function.args.vararg or function.args.kwonlyargs) else [None]

    def reaching(self, node) -> list:
        """The places that may have given this name its value here: back from the use to the first one it cannot pass by."""
        at = node
        while at in self.up and not isinstance(self.up[at][0], SCOPES):  # its own comprehension first
            at = self.up[at][0]
            if isinstance(at, COMPREHENSIONS) and (at, node.id) in self.given:
                return self.given[at, node.id]
        home = self.scope(node)
        if home is not None and (home, node.id) not in self.given:
            outer = home
            while outer is not None:
                outer = self.scope(outer)
                if (outer, node.id) in self.given:
                    return self.given[outer, node.id][-MOST:]  # by the time of the call any of them
            return []
        out, mine = [], self.blocks(node)
        looped = any(isinstance(a, LOOPS) for a, _ in mine)
        for place in reversed(self.given.get((home, node.id), ())):
            if place[0] > start(node) and not looped:
                continue
            path = self.blocks(place[1])
            if place[0] > start(node):
                if any(a[0] is b[0] and isinstance(a[0], LOOPS) for a, b in zip(path, mine)):
                    out.append(place)  # the turn before gave it
                continue
            if isinstance(place[1], LOOPS[:2]):
                path = [*path, (place[1], "body")]
            shared = [(a, b) for a, b in zip(path, mine) if a[0] is b[0]]
            if any(a[1] != b[1] and isinstance(a[0], ast.If) for a, b in shared):
                continue  # the other half of the same if
            out.append(place)
            if path == mine[:len(path)] or len(out) >= MOST:
                break
        return out
