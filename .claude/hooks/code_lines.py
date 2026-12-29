"""What a program written inside a Bash line starts, writes and reads: `python3 -c '…'`, `node -e '…'`, a script of the same line. shell_lines.py asks it. Not a hook itself.

A file the code writes comes back as the command `: >file`, one it reads as `: <file`, one it takes away as `rm file`: the guards know these."""
from __future__ import annotations

import ast
import os
import re

from code_names import name_of
from code_values import Values

STARTS = {"system", "popen", "run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput",
          "execv", "execve", "execvp", "execvpe", "spawnv", "spawnvp"}
GONE = {"remove", "unlink", "rmtree", "rmdir", "removedirs"}
WRITTEN = {"write_text", "write_bytes", "touch"}
READ = {"read_text", "read_bytes", "iterdir"}
LISTED = {"listdir", "scandir"}
COPIED = {"copy", "copy2", "copyfile", "copytree", "move"}
PLACES = ("path", "file", "src", "dst")  # rmtree(path=…), open(file=…), copy(src=…, dst=…)
MOST = 3000  # commands of one program


def mask(path: str) -> str:
    """A piece that is not known may be any name."""
    return path.replace("?", "*")


def read(path: str) -> list[list[str]]:
    return [[":", "<" + mask(path)]] if path.strip("?/*") and ">" not in path else []


def into(target: str, source) -> list[str]:
    """Written by a copy: the file itself, or the one of the same name in a folder."""
    return [":", ">" + (target if "." in os.path.basename(target) or not isinstance(source, str) else os.path.join(target, os.path.basename(source.rstrip("/")) or "?"))]


def python(code: str, args: list[str]) -> tuple[list[list[str]], list[str]]:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, MemoryError, RecursionError):
        return [], []
    started, lines, values = [], [], Values(tree, args)
    runs = {"subprocess", *(a.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name == "subprocess" and a.asname)}
    brought = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module in ("shutil", "os") for a in n.names}
    wanted = STARTS | GONE | WRITTEN | READ | LISTED | COPIED | {"open", "rename", "replace", "glob", "iglob"}
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        name, on = name_of(call.func), getattr(call.func, "value", None)
        if name not in wanted or name in ("run", "call") and isinstance(on, ast.Name) and on.id not in runs:
            continue  # guard.run(text): a method of something else
        if name == "remove" and on is not None and name_of(on) != "os":
            continue  # names.remove("runs"): a list
        if on is None and values.target_function(call):
            continue  # its own function of that name: what it does is judged where it is written
        for frame in values.frames(call):
            of = lambda node: values.of(node, frame)  # noqa: E731,B023
            given = call.args or [k.value for w in PLACES for k in call.keywords if k.arg == w]
            if name in STARTS:
                found = [of(n) for n in (*given[:3], *(k.value for k in call.keywords if k.arg in ("args", "cmd", "command")))]
                words = next((lists for f in found if (lists := [v for v in f if isinstance(v, list)])), [])
                started += words
                lines += [v for v in found[0] if isinstance(v, str)] if found and not (words and words[0] not in found[0]) else []
                continue
            own = lambda: [v for v in of(on) if isinstance(v, str)] if on is not None else []  # noqa: E731,B023
            first = [v for v in of(given[0]) if isinstance(v, str)] if given else []
            if name in GONE:  # os.remove(p), shutil.rmtree(p), Path(p).unlink()
                started += [["rm", *(["-r"] if name == "rmtree" else []), p] for p in first or own()]
            elif name in WRITTEN:  # Path(p).write_text(…)
                started += [[":", ">" + p] for p in own()]
            elif name in READ:
                started += [r for p in own() for r in read(p)]
            elif name in LISTED:
                started += [r for p in first for r in read(p)]
            elif name in ("glob", "iglob"):
                started += [r for row in of(call) if isinstance(row, list) for p in row for r in read(p)]
            elif name == "open":
                free = isinstance(call.func, ast.Name) or name_of(on) in ("io", "codecs", "os", "gzip")
                paths, mode = (first, given[1:2]) if free else (own(), given[:1])
                mode = [text for m in (*mode, *(k.value for k in call.keywords if k.arg == "mode")) for text in of(m) if isinstance(text, str)]
                writes = any(set(m) & set("wax+") for m in mode)
                started += [[":", ">" + p] for p in paths if writes]
                started += [r for p in paths if not writes or any("+" in m for m in mode) for r in read(p)]
            elif name in COPIED and name_of(on) == "shutil" or name in COPIED and on is None and name in brought or name in ("rename", "replace") and (name_of(on) == "os" or on is None and name in brought):
                gone = name in ("move", "rename", "replace")
                for a, b in values.together(given[:2], frame, 0) if len(given) > 1 else []:
                    started += [["rm", "-r", a]] if gone and isinstance(a, str) else read(a + "/**" if name == "copytree" else a) if isinstance(a, str) else []
                    started += [into(b, a)] if isinstance(b, str) else []
            elif name in ("rename", "replace") and len(given) == 1:  # Path(a).replace(b)
                for a in own():
                    started += [["rm", "-r", a], *([":", ">" + b] for b in first)]
        if len(started) + len(lines) > MOST:
            break
    return once(started), list(dict.fromkeys(lines))


def once(started: list[list[str]]) -> list[list[str]]:
    return [list(w) for w in dict.fromkeys(tuple(w) for w in started if w)]


JS_TEXT = re.compile(r"\s*(?:'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`)", re.S)
JS_SPACE = re.compile(r"(?:\s|/\*.*?\*/|//[^\n]*\n)*", re.S)
JS_UNKNOWN = re.compile(r"[\w$]+(?:\??\.[\w$]+|\([^()]*\)|\[[^\[\]]*\])*")
JS_ENV = re.compile(r"\s*process\.env(?:\.(\w+)|\[\s*['\"](\w+)['\"]\s*\])")
JS_ARG = re.compile(r"\s*process\.argv\[(\d+)\]")
JS_JOIN = re.compile(r"\s*(?:path\.)?(?:join|resolve)\(")
JS_NAME = re.compile(r"\s*([A-Za-z_$][\w$]*)(?!\s*[\w$(\[.])")
JS_GIVEN = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=(?!=)")
JS_CALL = re.compile(r"(?:\b(fs|promises|fsp)\s*\.\s*)?\b(execSync|execFileSync|execFile|exec|spawnSync|spawn|fork|readFileSync|readFile|readdirSync|readdir|createReadStream|writeFileSync|writeFile|appendFileSync|appendFile"
                     r"|createWriteStream|rmSync|unlinkSync|rmdirSync|rm|unlink|rmdir|copyFileSync|copyFile|cpSync|renameSync|rename)\(")


class Js:
    """The same for JavaScript, by its words: texts, names given once, process.env, path.join."""

    def __init__(self, code: str, args: list[str]):
        self.code, self.args, self.given, self.busy, self.known = code, args, {}, set(), {}
        for m in JS_GIVEN.finditer(code):
            self.given.setdefault(m[1], []).append(m.end())

    def name(self, name: str) -> str:
        places = self.given.get(name, ())
        if len(places) != 1 or name in self.busy or len(self.busy) > 20:
            return "?"
        if name not in self.known:
            self.busy.add(name)
            self.known[name] = (self.value(places[0])[0] or "?")[:10_000]
            self.busy.discard(name)
        return self.known[name]

    def inserted(self, m: re.Match) -> str:
        """${name}, ${process.env.X} inside `…`."""
        word = m[1].strip()
        env = JS_ENV.fullmatch(word)
        return f"${{{env[1] or env[2]}}}" if env else self.name(word) if re.fullmatch(r"[\w$]+", word) else "?"

    def value(self, at: int) -> tuple[str | None, int]:
        """(the text that begins here, where it is over); None — not known."""
        out = None
        for _ in range(50):
            at = JS_SPACE.match(self.code, at).end()
            if m := JS_TEXT.match(self.code, at):
                part = next(g for g in m.groups() if g is not None)
                if m[3] is not None:
                    part = re.sub(r"\$\{([^{}]*)\}", self.inserted, part)
                part = re.sub(r"\\(.)", lambda c: {"n": "\n", "t": "\t", "\n": ""}.get(c[1], c[1]), part, flags=re.S)
            elif m := JS_ENV.match(self.code, at):
                part = f"${{{m[1] or m[2]}}}"
            elif m := JS_ARG.match(self.code, at):
                part = self.args[int(m[1]) - 2] if 2 <= int(m[1]) < len(self.args) + 2 else "?"
            elif m := JS_JOIN.match(self.code, at):
                parts, end = self.listed(m.end())
                part = "/".join(parts)
                m = re.compile(r"\s*\)").match(self.code, end)
            elif m := JS_NAME.match(self.code, at):
                part = self.name(m[1])
            elif m := JS_UNKNOWN.match(self.code, at):  # opts.remote, name.trim()
                part = "?"
            if not m:
                return out, at
            out, at = (out or "") + part, m.end()
            if not (plus := re.compile(r"\s*\+").match(self.code, at)):
                break
            at = plus.end()
        return out, at

    def past(self, at: int) -> int:
        """Over what is not known, to the comma or bracket that ends it."""
        m = re.compile(r"\s*").match(self.code, at)
        if self.code[m.end():m.end() + 1] in (",", "]", ")", ""):
            return at
        deep, i = 0, at
        while i < len(self.code) and i < at + 2000:
            ch = self.code[i]
            if text := JS_TEXT.match(self.code, i) if ch in "'\"`" else None:
                i = text.end()
                continue
            if ch in ",)]}" and not deep:
                return i
            deep += (ch in "([{") - (ch in ")]}")
            i += 1
        return at

    def listed(self, at: int) -> tuple[list[str], int]:
        """Values with commas between them."""
        out = []
        while len(out) < 100:
            value, at = self.value(at)
            on = self.past(at)
            if value is None and on == at:
                break
            out.append(value if value is not None and on == at else (value or "") + "?")
            at = on
            if not (comma := re.compile(r"\s*,").match(self.code, at)):
                break
            at = comma.end()
        return out, at


def node(code: str, args: list[str]) -> tuple[list[list[str]], list[str]]:
    started, lines, js = [], [], Js(code := code[:200_000], args)
    for call in list(JS_CALL.finditer(code))[:MOST]:
        name = call[2].removesuffix("Sync")
        if name in ("rm", "unlink", "rmdir", "rename") and not call[1] and not call[2].endswith("Sync"):
            continue
        first, at = js.value(call.end())
        if first is None:
            continue
        if name in ("exec", "execFile", "spawn", "fork"):
            words = re.compile(r"\s*,\s*\[").match(code, at)
            if words:
                started.append([first, *js.listed(words.end())[0]])
            else:
                lines.append(first)
        elif name in ("readFile", "readdir", "createReadStream"):
            started += read(first)
        elif name in ("rm", "unlink", "rmdir"):
            started.append(["rm", first])
        elif name in ("copyFile", "cp", "rename"):
            comma = re.compile(r"\s*,").match(code, at)
            second = js.value(comma.end())[0] if comma else None
            started += [["rm", first]] if name == "rename" else read(first)
            started += [into(second, first)] if second else []
        else:
            started.append([":", ">" + first])
    return once(started), list(dict.fromkeys(lines))


def language(name: str) -> str | None:
    return "python" if re.fullmatch(r"python[\d.]*", name) else "node" if name in ("node", "tsx", "ts-node") else None


def in_code(name: str, argv: list[str]) -> tuple[list[list[str]], list[str]]:
    """(commands as words, command lines) of `python3 -c '…'` and `node -e '…'`."""
    kind = language(name)
    if not kind:
        return [], []
    flag = next((i for i, a in enumerate(argv[1:], 1) if (re.fullmatch(r"-[A-Za-z]*c", a) if kind == "python" else a in ("-e", "--eval", "-p", "-pe"))), None)
    if flag is None or flag + 1 >= len(argv):
        return [], []
    before = argv[argv.index("-") + 1:flag] if "-" in argv[:flag] else []  # python3 - its words <<E
    return of_script(kind, argv[flag + 1], [*before, *argv[flag + 2:]])


def of_script(kind: str, code: str, args: list[str]) -> tuple[list[list[str]], list[str]]:
    try:
        return python(code, args) if kind == "python" else node(code, args)
    except RecursionError:  # an expression as deep as a well
        return [], []


__all__ = ["in_code", "language", "of_script"]
