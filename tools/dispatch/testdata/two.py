"""Two computers in one temporary folder: a main one and its helper, each with a workshop, a state and clones of its own. The processes, git and the connection are real;
instead of ssh the helper starts link.py itself, instead of agent-term there is a small script that remembers what it was asked."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import machines  # noqa: E402
import test_dispatch as td  # noqa: E402

TERM = '''#!/usr/bin/env python3
import fcntl, json, os, pathlib, sys
at = pathlib.Path(os.environ["AGENT_TERM_DIR"]) / "fake.json"
at.parent.mkdir(parents=True, exist_ok=True)
lock = open(at.with_suffix(".lock"), "a")
fcntl.flock(lock, fcntl.LOCK_EX)
d = json.loads(at.read_text()) if at.exists() else {"terminals": [], "agents": [], "sent": []}
a = sys.argv[1:-1]
arg = lambda n: a[a.index(n) + 1]
out = {}
if a[:2] == ["terminal", "create"]:
    n = len(d["terminals"]) + 1
    out = {"terminal": {"handle": f"own_{at.parent.parent.name}{n}", "paneKey": f"{at.parent.parent.name}{n}"}}
    d["terminals"].append({**out["terminal"], "worktreePath": arg("--worktree")[5:]})
elif a[:2] == ["terminal", "list"]:
    out = {"terminals": d["terminals"]}
elif a[:2] == ["agent", "list"]:
    out = {"agents": d["agents"]}
elif a[:2] == ["terminal", "send"]:
    d["sent"].append(arg("--text"))
elif a[:2] == ["terminal", "close"]:
    d["terminals"] = [t for t in d["terminals"] if t["handle"] != arg("--terminal")]
elif a[:2] == ["terminal", "read"]:
    out = {"terminal": {"status": "running", "tail": ["Allow this command?", "1. Yes"]}}
tmp = at.with_suffix(f".{os.getpid()}")
tmp.write_text(json.dumps(d))
tmp.replace(at)
print(json.dumps({"ok": True, "result": out}))
'''


class Two(foreign.World):
    def setUp(self):
        super().setUp()
        fake = self.root / "bin/agent-term"
        foreign.write(self.root, {"bin/agent-term": TERM, "bin/claude": "#!/bin/sh\n"})
        for name in ("agent-term", "claude"):
            (self.root / "bin" / name).chmod(0o755)
        os.environ.update(UML_PAGE="0", AGENT_TERM_BIN=str(fake), PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", UML_STATE=str(self.root / "state"),
                          UML_LOAD_PER_CORE="0", UML_DISK_FREE_GB="500", UML_HEAT_LEVEL="0")
        td.git(self.root, "clone", "-q", str(self.root / "toys.git"), "toys2")
        td.git(self.root, "clone", "-q", str(self.root / "lib.git"), "lib2")
        table = json.dumps(self.table()).replace(str(self.root / "toys") + '"', str(self.root / "toys2") + '"').replace(str(self.root / "lib") + '"', str(self.root / "lib2") + '"')
        self.hub2 = self.repo("hub2", {"CLAUDE.md": "# the workshop\n", "PROJECT.md": "---\nkind: hub\n---\n", "projects/kit/k.js": "1\n", "repos.json": table}, tools=True)
        self.trust(self.toys, self.lib, self.root / "toys2", self.root / "lib2")
        self.far = core.Paths(state=self.root / "far", hub=self.hub2)
        for paths in (self.paths, self.far):
            paths.ensure()
        core.write_json(machines.folder(self.paths.state) / "book/known.json", {"added": "now"})
        self.join()
        self.worker = None
        self.addCleanup(self.cut)

    def join(self, since: float | None = None) -> None:
        core.write_json(self.far.state / "helper.json", {"name": "book", "to": ["me@main"], "key": "/none", "since": since or time.time() - 5})

    def env(self, far: bool = False, **more) -> dict:
        link = [sys.executable, "-B", str(self.hub / "tools/dispatch/link.py"), "book"]
        return {**os.environ, "UML_STATE": str((self.far if far else self.paths).state), "UML_LINK": json.dumps(["env", f"UML_STATE={self.paths.state}", *link]), **more}

    def connect(self, **more) -> None:
        """The helper's process begins; back when the main computer has heard it."""
        self.worker = subprocess.Popen([sys.executable, "-B", str(self.hub2 / "tools/dispatch/assist.py"), "serve", str(self.far.state)], env=self.env(True, **more), cwd="/")
        at = machines.seen(self.paths.state, "book")
        self.until(lambda: machines.seen(self.paths.state, "book") > at, "the helper has not connected")

    def cut(self) -> None:
        if self.worker:
            self.worker.terminate()
            self.worker.wait()
            self.worker = None
            late = time.monotonic() + 20  # what it has started still writes: the folder is removed only after that
            while subprocess.run(["pgrep", "-f", f"{self.far.state}|{self.hub2}/|{self.root}/bin/"], capture_output=True).returncode == 0 and time.monotonic() < late:
                time.sleep(0.05)

    def until(self, true, why: str, wait: float = 30.0):
        end = time.monotonic() + wait
        while not (found := true()):
            if time.monotonic() > end:
                self.fail(f"{why}: {core.read_json(self.far.state / 'assist/now.json', None)}")
            time.sleep(0.1)
        return found

    def dispatch(self, *argv, far: bool = False, **env) -> str:
        done = self.tried(*argv, far=far, **env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def tried(self, *argv, far: bool = False, **env) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, "-B", str((self.hub2 if far else self.hub) / "tools/dispatch/dispatch"), *map(str, argv)], env=self.env(far, **env), capture_output=True, text=True, cwd="/")

    def begin(self, *more, **env) -> dict:
        """A start from the main computer; the record there."""
        said = self.dispatch("start", "--project", "game", "--title", "Storm", "--task-file", self.task, *more, **env)
        return core.load_run(self.paths, said.split()[1])

    def terms(self, paths) -> dict:
        return core.read_json(paths.state / "terms/fake.json", None) or {"terminals": [], "agents": [], "sent": []}
