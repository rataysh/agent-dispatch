"""Our own terminal host: off by default, commands go where the run lives, and the whole way on a real agent-term."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import terminals  # noqa: E402
from test_dispatch import Base, FakeShell  # noqa: E402

TOOL = Path(__file__).resolve().parents[1] / "agent-term"
# Instead of Claude Code: calls the hooks from its settings file, asks a question, waits for the answer and ends the turn.
CLAUDE = """#!/usr/bin/env python3
import json, subprocess, sys
hooks = json.load(open(sys.argv[sys.argv.index("--settings") + 1]))["hooks"]
def event(name, **kw):
    for group in hooks.get(name, []):
        for h in group["hooks"]:
            subprocess.run(h["command"], shell=True, input=json.dumps({"hook_event_name": name, **kw}), text=True)
event("UserPromptSubmit")
print("Delete the build folder?\\n❯ 1. Yes\\n  2. No", flush=True)
event("PermissionRequest", tool_name="Bash")
answer = input()
event("PostToolUse", tool_name="Bash")
event("Stop", last_assistant_message="answer: " + answer)
input()
"""


class Routing(Base):
    def setUp(self):
        super().setUp()
        self.sh.terms = self.paths.state / "terms"
        self.sh.terms.mkdir(parents=True)

    def test_orca_by_default(self):
        with mock.patch.dict(os.environ):
            del os.environ["UML_TERMINALS"]
            self.assertEqual(terminals.kind(self.hub), "orca")
        run = self.start()
        core.orca_snapshot(self.sh)
        self.assertEqual({c[0] for c in self.sh.calls if "terminal" in c}, {"ORCA"})
        self.assertNotIn("AGENT_TERM_BIN", next(self.paths.settings.iterdir()).read_text())
        with self.assertRaisesRegex(core.DispatchError, "in Orca"):
            core.attach_command(self.sh, self.paths, run["run_id"])

    def test_not_built_is_said_before_anything_is_made(self):
        with mock.patch.dict(os.environ, UML_TERMINALS="own", AGENT_TERM_BIN="/none"):
            with self.assertRaisesRegex(core.DispatchError, "is not built"):
                self.start()
        self.assertEqual(core.load_runs(self.paths), [])

    def test_only_claude_gets_state_hooks(self):
        """The Antigravity adapter would run them too, but never sends the end of a turn: the agent would stay working for ever."""
        built = self.paths.hub / "agent-term"
        built.write_text("")
        built.chmod(0o755)
        with mock.patch.dict(os.environ, UML_TERMINALS="own", AGENT_TERM_BIN=str(built)), mock.patch.object(self.sh, "orca", return_value={}):
            for agent, hooked in (("claude", True), ("codex", False), ("antigravity", False)):
                for old in self.paths.settings.glob("*"):  # the file name is a hash: equal settings would give no new one
                    old.unlink()
                core.cmd_start(self.sh, self.paths, "demo-a", "T", str(self.task), agent=agent)
                body = "".join(p.read_text() for p in self.paths.settings.glob("*.json"))
                self.assertTrue(body)
                self.assertEqual("AGENT_TERM_BIN" in body, hooked, agent)
                self.assertEqual('"tui": "default"' in body, hooked, agent)

    def test_codex_keeps_history_only_in_own_terminal(self):
        """The full-screen view keeps the past to itself: read would give one screen."""
        run = {"run_id": "r", "agent": "codex", "model": "m", "brief": "b", "worktree": str(self.paths.hub), "role": "research",
               "status_file": "s", "report": "o"}
        for own in (True, False):
            self.assertEqual("--no-alt-screen" in core.agents.argv(run, Path("s.json"), own), own)

    def test_unknown_place_is_an_error(self):
        with mock.patch.dict(os.environ, UML_TERMINALS="tmux"), self.assertRaises(core.workshop.Broken):
            self.start()

    def test_silent_codex_is_not_an_alarm_but_silent_claude_is(self):
        run = {"run_id": "r", "project": "p", "agent": "codex"}
        unknown = {"state": "unknown"}
        for agent, alarm in (("codex", False), ("claude", True)):
            seen = {"unseen": {"r": 0}}
            _, lost = core.seen_without_orca(self.paths, {**run, "agent": agent}, seen, 9999, None, unknown)
            self.assertEqual(bool(lost), alarm)


# Instead of cargo: counts the calls and puts the program where the real one does.
CARGO = """#!/bin/sh
echo x >> "$(dirname "$0")/calls"
[ -z "$FAKE_CARGO_ERR" ] || { echo "$FAKE_CARGO_ERR" >&2; exit 101; }
mkdir -p target/release && printf '#!/bin/sh\\n' > target/release/agent-term && chmod +x target/release/agent-term
"""


class Build(unittest.TestCase):
    """The program is built by itself at the first start and is updated only when nobody works on it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub, self.bin, self.terms = (Path(tmp.name) / n for n in ("hub", "bin", "terms"))
        self.tool = self.hub / terminals.TOOL
        for d in (self.tool / "src", self.bin, self.terms):
            d.mkdir(parents=True)
        for n in ("Cargo.toml", "Cargo.lock", "src/main.rs"):
            (self.tool / n).write_text(n)
        (self.bin / "cargo").write_text(CARGO)
        (self.bin / "cargo").chmod(0o755)
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": tmp.name}
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        for name in ("AGENT_TERM_BIN", "FAKE_CARGO_ERR"):
            os.environ.pop(name, None)

    def ready(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            got = terminals.ready(self.hub, self.terms)
        self.assertEqual(got, str(self.hub / terminals.BUILT))
        return err.getvalue()

    def built(self):
        calls = self.bin / "calls"
        return len(calls.read_text().split()) if calls.exists() else 0

    def test_once_then_again_only_for_new_sources_and_no_live_terminals(self):
        self.ready()
        self.ready()
        self.assertEqual(self.built(), 1)
        (self.tool / "src/main.rs").write_text("new")
        live = self.terms / "own_1.json"
        live.write_text("{}")
        self.ready()
        self.assertEqual(self.built(), 1)  # another terminal works — the program is not changed under it
        live.unlink()
        self.ready()
        self.assertEqual(self.built(), 2)
        (self.tool / "src/sys").mkdir()
        (self.tool / "src/sys/mod.rs").write_text("a file in a folder counts too")
        self.ready()
        self.assertEqual(self.built(), 3)

    def test_failed_update_keeps_the_working_program(self):
        self.ready()
        (self.tool / "src/main.rs").write_text("broken")
        os.environ["FAKE_CARGO_ERR"] = "error: expected item"
        self.assertIn("stays as it was", self.ready())

    def test_says_what_to_install(self):
        for system, compiler, newer, rust in ((terminals.MAC, "xcode-select --install", "brew upgrade rust", "brew install rust"),
                                              (terminals.LINUX, "apt install build-essential", "rustup update", "rustup.rs")):
            for err, want in (("error: linker `cc` not found", compiler),
                              ("error: package `x` cannot be built because it requires rustc 1.90 or newer", newer),
                              ("error: failed to download from `registry index`", "The network is needed"),
                              ("error: expected item", "expected item")):
                os.environ["FAKE_CARGO_ERR"] = err
                with self.subTest(err), mock.patch.object(terminals, "INSTALL", system), self.assertRaisesRegex(terminals.NotBuilt, want):
                    self.ready()
            with mock.patch.multiple(terminals, cargo=lambda: None, INSTALL=system), self.assertRaisesRegex(terminals.NotBuilt, rust):
                self.ready()


class RealShell(FakeShell):
    """The copy and the resources are fake, the terminals are real; Orca must not be called."""

    def run(self, argv, cwd=None, timeout=120, env=None):
        if argv[0] == "ORCA":
            raise AssertionError("Orca was called")
        return super().run(argv, cwd=cwd, timeout=timeout, env=env)


@unittest.skipUnless(shutil.which("cargo") and TOOL.is_dir(), "no cargo — nothing to build with")
class WholeWay(Base):
    def setUp(self):
        super().setUp()
        sys.path.insert(0, str(TOOL))
        import testkit
        own = tempfile.TemporaryDirectory()  # outlives tearDown: the terminal must be closed after it too
        self.addCleanup(own.cleanup)
        built = testkit.build_into(Path(own.name))
        home = Path(self.tmp.name) / "home"
        (home / "bin").mkdir(parents=True)
        (home / "bin/claude").write_text(CLAUDE)
        (home / "bin/claude").chmod(0o755)
        (home / ".profile").write_text(f'PATH="{home}/bin:{os.environ["PATH"]}"\n')
        (Path(self.tmp.name) / "wt/projects/demo-a").mkdir(parents=True)
        os.environ.update(UML_TERMINALS="own", AGENT_TERM_BIN=str(built), HOME=str(home), SHELL="/bin/sh")
        self.sh = RealShell(wt_path=str(Path(self.tmp.name) / "wt"))
        self.sh.terms = self.paths.state / "terms"

    def event(self, seen, want):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            got = core.detect_events(self.paths, core.orca_snapshot(self.sh), seen, reason=lambda r: core.screen_reason(self.sh, r))
            if any(want in e for e in got):
                return got
            time.sleep(0.05)
        self.fail(f"no event \"{want}\"; screen: {self.sh.orca('terminal', 'list', own=True)}")

    def test_question_answer_done_stop(self):
        run, seen = self.start(), {}
        self.addCleanup(lambda: core.close_terminal(self.sh, run))
        self.assertTrue(terminals.is_own(run["terminal"]))
        self.event(seen, "agent waiting — Delete the build folder?")
        self.assertIn("agent: waiting", "\n".join(core.cmd_status(self.sh, self.paths)))
        core.cmd_send(self.sh, self.paths, run["run_id"], "yes, delete")
        self.event(seen, "agent done — answer: yes, delete")
        argv, env = core.attach_command(self.sh, self.paths, run["run_id"])
        self.assertEqual((argv[1:], env["AGENT_TERM_DIR"]), (["attach", run["terminal"]], str(self.sh.terms)))
        os.environ["UML_TERMINALS"] = "orca"  # the default is back — the run is still found at our own host
        self.assertEqual(self.sh.orca("terminal", "list", own=True)["terminals"][0]["title"], "demo-a: Storm")
        core.close_terminal(self.sh, run)
        self.assertFalse(terminals.any_own(self.sh.terms))
        core.close_terminal(self.sh, run)  # already closed — not an error

    def test_vanished_terminal_is_reported(self):
        run, seen = self.start(), {}
        self.event(seen, "waiting")
        info = self.sh.orca("terminal", "list", own=True)["terminals"][0]
        os.kill(info["pid"], 9)
        self.event(seen, "the agent's terminal is gone")
        self.assertEqual(json.loads(json.dumps(self.sh.orca("agent", "list", own=True))), {"agents": []})
        self.assertIsNotNone(run)


if __name__ == "__main__":
    unittest.main()
