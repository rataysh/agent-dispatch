"""The plugin as a person has it: the tool in one folder, the personal in another, the engine made of both. Git, copies and hooks are real."""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import connect  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import foreign  # noqa: E402


class Installed(foreign.World):
    def setUp(self):
        super().setUp()
        os.environ.update(UML_PAGE="0", UML_STATE=str(self.root / "state"), AGENT_DISPATCH_HOME=str(self.root / "mine"))
        self.engine, self.mine = self.root / "state/core", self.root / "mine"
        self.source = self.version("0.1.0")
        self.paths = core.Paths(state=self.root / "state", hub=self.engine)
        self.paths.ensure()
        engine.sync(self.engine, self.source, "0.1.0")

    def version(self, number: str, more: dict | None = None) -> Path:
        plugin = self.root / f"plugin-{number}"
        foreign.put_tools(plugin / "core")
        foreign.write(plugin, {".claude-plugin/plugin.json": json.dumps({"version": number}), "core/CLAUDE.md": f"# rules of {number}\n", "core/PROJECT.md": "---\nkind: hub\n---\n",
                               **(more or {})})
        return plugin / "core"

    def connect(self, folder: Path, **kw) -> list[str]:
        return connect.connect(self.paths, str(folder), **kw)

    def folder(self, name="notes", **files) -> Path:
        path = self.root / name
        foreign.write(path, files or {"a.txt": "one\n", "deep/b.txt": "two\n"})
        self.trust(self.toys, path)
        return path

    def call(self, *argv, stdin=None, env=None) -> subprocess.CompletedProcess:
        return subprocess.run([str(a) for a in argv], input=json.dumps(stdin) if stdin is not None else "", capture_output=True, text=True, env={**os.environ, **(env or {})})

    def dispatch(self, *argv, env=None) -> subprocess.CompletedProcess:
        return self.call(sys.executable, "-B", self.engine / "tools/dispatch/dispatch", *argv, env=env)
