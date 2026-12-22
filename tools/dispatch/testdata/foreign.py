"""A made-up workshop and the project game in a repository of its own, toys: real git, real copies and hooks, fake terminals."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import demo  # noqa: E402
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402

REPO = HERE.parents[2]
CARD = "---\nkind: web\npublish: none\nchecks: test -f ok.txt\n---\nA practice game.\n"

STACK = json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": 'sh "$CLAUDE_PROJECT_DIR/../../stacks/hook.sh" rules.py web'}]}]}})


class Shell(td.FakeShell):
    """The terminals are fake, tools/worktree/new and git are real, gh gives the test's answers."""

    def __init__(self):
        super().__init__()
        self.gh = lambda argv: (1, "", "gh is not set up")

    def run(self, argv, cwd=None, timeout=120, env=None):
        if argv[0].endswith("worktree/new"):
            return core.Shell.run(self, argv, cwd=cwd, timeout=timeout, env=env)
        if argv[0] == "gh":
            self.calls.append(list(argv))
            return self.gh(argv)
        return super().run(argv, cwd=cwd, timeout=timeout, env=env)


def write(root: Path, files: dict) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def put_tools(folder: Path) -> None:
    """The code of the workshop, without its tests."""
    skip = shutil.ignore_patterns("test*", "__pycache__")
    for rel in (".agents", ".claude/hooks", ".claude/settings.json", "tools/dispatch", "tools/worktree", "tools/worktree-gc", "tools/stack", "tools/agent-hooks",
                "tools/repo-hygiene", "stacks/hook.sh", "stacks/rules.py", "work/_template"):
        src = REPO / rel
        (folder / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, folder / rel, ignore=skip) if src.is_dir() else shutil.copy2(src, folder / rel)


class World(unittest.TestCase):
    row: dict = {}      # what else the project's row says
    maxDiff = None

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        for key in [k for k in os.environ if k.startswith(("UML_", "CLAUDE_"))]:
            del os.environ[key]
        tmp = tempfile.TemporaryDirectory(dir=os.path.realpath("/var/tmp"))  # not /tmp: the hooks let temporary folders through
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        os.environ.update(UML_WORKTREES=str(self.root / "copies"), CLAUDE_CONFIG_DIR=str(self.root / "claude"),
                          GIT_CONFIG_GLOBAL=str(self.root / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        write(self.root, {"gitconfig": "[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n[init]\n\tdefaultBranch = main\n"})
        self.toys = self.repo("toys", {"CLAUDE.md": "# rules of the games\n", "game/PROJECT.md": CARD, "game/ok.txt": "ok\n", "game/CLAUDE.md": "# game — a game\n",
                                       "game/docs/backlog.md": "# Backlog of the game\n\n## To do\n\n- **Storm.** A mode.\n", "other/PROJECT.md": CARD,
                                       "other/a.js": "1\n", "kit/kit.js": "1\n",
                                       ".claude/settings.json": '{"disableAllHooks": true}'})
        self.lib = self.repo("lib", {"shared/x.js": "1\n", "private/y.js": "1\n"})
        self.hub = self.repo("hub", {"CLAUDE.md": "# the workshop\n\nEach folder has its own `CLAUDE.md`.\n", "PROJECT.md": "---\nkind: hub\n---\n",
                                     "projects/old/PROJECT.md": CARD, "projects/old/ok.txt": "ok\n", "projects/kit/k.js": "1\n",
                                     "stacks/web/CLAUDE.md": "# web — rules\n", "stacks/web/settings.json": STACK,
                                     "work/problems/README.md": "# Problems\n", "docs/backlog.md": "# Backlog\n",
                                     "repos.json": json.dumps(self.table())}, tools=True)
        self.trust(self.toys, self.lib)
        self.paths = core.Paths(state=self.root / "state", hub=self.hub)
        self.sh = Shell()
        self.task = self.root / "task.md"
        self.task.write_text("Make the 'storm' mode.")

    def table(self) -> dict:
        return {"repos": {"toys": {"url": str(self.root / "toys.git"), "clone": str(self.root / "toys")},
                          "lib": {"url": str(self.root / "lib.git"), "clone": str(self.root / "lib")}},
                "projects": {"game": {"repo": "toys", "folder": "game", "read": {"hub": ["projects/kit"], "toys": ["kit"], "lib": ["shared"]}, **self.row}}}

    def repo(self, name: str, files: dict, tools: bool = False) -> Path:
        td.git(self.root, "init", "-q", "--bare", "-b", "main", f"{name}.git")
        td.git(self.root, "clone", "-q", str(self.root / f"{name}.git"), name)
        folder = self.root / name
        if tools:
            put_tools(folder)
            demo.connect(folder)
        write(folder, files)
        self.push(folder, "init")
        return folder

    def push(self, folder: Path, message: str, files: dict | None = None) -> None:
        write(folder, files or {})
        td.git(folder, "checkout", "-q", "-B", "main")
        td.git(folder, "add", "-A")
        td.git(folder, "commit", "-qm", message)
        td.git(folder, "push", "-q", "origin", "main")

    def relist(self, change) -> None:
        """Change repos.json in the workshop's main."""
        data = self.table()
        change(data)
        self.push(self.hub, "repos", {"repos.json": json.dumps(data)})

    def trust(self, *folders: Path) -> None:
        write(self.root, {"claude/.claude.json": json.dumps({"projects": {str(f): {"hasTrustDialogAccepted": True} for f in folders}})})

    def start(self, project="game", role="lead", base="main", **kw) -> dict:
        return core.cmd_start(self.sh, self.paths, project, "Storm", str(self.task), role, base, **kw)

    def command(self) -> str:
        """The command that started the last agent."""
        call = self.sh.term_calls(["terminal", "create"])[-1]
        return call[call.index("--command") + 1]

    def agent_env(self) -> dict:
        """The variables it was started with, from the command itself."""
        words = shlex.split(self.command().split("&& ")[-1])
        return dict(w.split("=", 1) for w in words[:words.index("claude")])

    def hook(self, name: str, tool: str, payload: dict, cwd: Path, env: dict | None = None) -> str | None:
        """The refusal of a hook from the agent's copy, with its variables; None — it let the call through."""
        env = self.agent_env() if env is None else env
        p = subprocess.run([sys.executable, "-B", f"{env.get('UML_HUB', self.hub)}/.claude/hooks/{name}.py"], text=True, capture_output=True,
                           env={**os.environ, **env}, input=json.dumps({"tool_name": tool, "tool_input": payload, "cwd": str(cwd), "session_id": "S"}))
        self.assertEqual((p.returncode, p.stderr), (0, ""))
        return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if p.stdout.strip() else None

    def commit(self, run: dict, files: dict, message: str = "work") -> None:
        copy = Path(run["repo_copy"])
        write(copy, files)
        td.git(copy, "add", "-A", "--sparse")
        td.git(copy, "commit", "-qm", message)

    def log(self, name: str, ref: str = "main") -> list[str]:
        return subprocess.run(["git", "-C", str(self.root / f"{name}.git"), "log", "--format=%s", ref], capture_output=True, text=True).stdout.split("\n")[:-1]

    def status(self, run: dict, **kv) -> None:
        lines = {"state": "active", "needs_owner": "none", "shipped": "none", "next": "go on", **kv}
        Path(run["status_file"]).write_text("".join(f"{k}: {v}\n" for k, v in lines.items()))
