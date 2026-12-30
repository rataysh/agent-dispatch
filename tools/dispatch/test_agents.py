"""Starting any model one way: the command and rights of Codex and Antigravity, a researcher, an end without the agent's own state."""
import json
import os
import re
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agents  # noqa: E402
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class Start(td.Base):
    def setUp(self):
        super().setUp()
        self.copy = Path(self.tmp.name) / "copy"
        self.copy.mkdir()
        (self.copy / ".git").write_text("gitdir: /repo/.git/worktrees/copy\n")
        self.sh.wt_path = str(self.copy)

    def launch(self, agent="claude", role="lead", **kw):
        run = core.cmd_start(self.sh, self.paths, "demo-a", "Storm", str(self.task), role, agent=agent, **kw)
        cmd = self.sh.term_calls(["terminal", "create"])[-1][-2]
        return run, cmd, shlex.split(cmd.split("&& ", 1)[-1])

    def value(self, argv, flag):
        return argv[argv.index(flag) + 1]


class TestCommands(Start):
    def test_default_is_claude_opus_medium(self):
        run, cmd, argv = self.launch()
        self.assertEqual((run["agent"], run["model"], run["effort"]), ("claude", "opus", "medium"))
        self.assertIn("--model opus --effort medium", cmd)
        self.assertNotIn("not Claude Code", Path(run["brief"]).read_text())

    def test_an_idle_talk_is_compacted_before_its_cache_expires(self):
        """Claude Code only, every role; the number the person has set stays."""
        name = agents.own_settings.IDLE[0]
        for no, (own, expected) in enumerate(((None, "100000"), ("", "100000"), ("150000", "150000"))):
            with mock.patch.dict(os.environ):
                os.environ.pop(name, None)
                if own is not None:
                    os.environ[name] = own
                for role in agents.ROLES:
                    task = {"scope": f"projects/demo-a/{no}", "done": "a test"} if role == "worker" else {}
                    _, _, argv = self.launch("claude", role, **task)
                    self.assertIn(f"{name}={expected}", argv[:argv.index("claude")], (own, role))
                for agent in ("codex", "antigravity"):
                    self.assertNotIn(name, self.launch(agent)[1], (own, agent))

    def test_no_program_gets_full_access(self):
        for agent in agents.DEFAULTS:
            for role in ("lead", "research"):
                _, cmd, _ = self.launch(agent, role)
                for word in ("dangerously", "bypass", "danger-full-access", "always-proceed", "yolo"):
                    self.assertNotIn(word, cmd, (agent, role))

    def test_codex_sandbox(self):
        run, _, argv = self.launch("codex")
        self.assertIn("codex", argv)
        self.assertEqual((self.value(argv, "--model"), self.value(argv, "--sandbox"), self.value(argv, "--ask-for-approval")),
                         ("gpt-6.3-astra", "workspace-write", "never"))
        self.assertIn('model_reasoning_effort="low"', argv)
        self.assertIn("--no-daemon", argv)
        roots = json.loads(next(a for a in argv if "writable_roots" in a).split("=", 1)[1])
        self.assertIn(run["status_file"], roots)
        self.assertIn(str(self.paths.state / "reports" / f"{run['run_id']}.md"), roots)
        self.assertIn("/repo/.git/worktrees/copy", roots)
        self.assertIn("/repo/.git/refs/heads/wt", roots)
        for closed in ("/repo/.git", str(self.paths.state), str(self.paths.runs), str(self.paths.status)):
            self.assertNotIn(closed, roots)  # consents, other runs' statuses and git hooks are closed

    def test_a_relative_link_to_the_git_folder(self):
        """worktree.useRelativePaths of git 2.48+: the sandbox needs the full path."""
        (self.copy / ".git").write_text("gitdir: ../repo/.git/worktrees/copy\n")
        shared = Path(self.tmp.name) / "repo/.git"
        run = {"worktree": str(self.copy), "role": "lead"}
        self.assertEqual(agents.git_store(run), (shared / "worktrees/copy", shared))
        self.assertIn(str(shared / "objects"), agents.git_dirs(run))

    def test_antigravity_settings_and_guards(self):
        run, cmd, argv = self.launch("antigravity")
        self.assertIn("agy", argv)
        self.assertEqual(self.value(argv, "--model"), "gemini-4-neon-high")
        self.assertIn("--no-server", argv)
        self.assertNotIn("--effort", argv)
        data = json.loads(Path(self.value(argv, "--settings")).read_text())
        self.assertEqual((data["agentMode"], data["enableTerminalSandbox"]), ("auto", True))
        self.assertEqual(data["trustedWorkspaces"], [str(self.copy)])
        self.assertIn(f"write_file({run['status_file']})", data["permissions"]["allow"])
        self.assertFalse([a for a in data["permissions"]["allow"] if a in ("command(*)", "write_file(*)")])
        self.assertIn("UML_SETTINGS=", cmd)
        for path in (self.copy / ".git", "/repo/.git"):  # otherwise reading .git hangs the agent with a window
            self.assertIn(f"read_file({path})", data["permissions"]["allow"])
        self.assertNotIn("write_file(/repo/.git)", data["permissions"]["allow"])
        self.assertIn("command(git push)", data["permissions"]["deny"])

    def test_model_effort_and_program_are_checked(self):
        run, _, argv = self.launch("codex", model="gpt-x", effort="high")
        self.assertIn('model_reasoning_effort="high"', argv)
        for bad in ({"agent": "gemini"}, {"model": "x; rm"}, {"effort": "ultra"}):
            with self.assertRaises(core.DispatchError):
                self.launch(**bad)

    def test_brief_tells_other_programs_how_to_report(self):
        for agent in ("codex", "antigravity"):
            run, cmd, _ = self.launch(agent)
            brief = Path(run["brief"]).read_text()
            for text in ("not Claude Code", "projects/demo-a/CLAUDE.md`; a file that is not there has no rules", "needs_owner", run["status_file"], "the dispatcher merges"):
                self.assertIn(text, brief)
            self.assertIn(f"`{self.paths.state / 'reports' / run['run_id']}.md`", brief, "where its report is")
            self.assertNotIn("cd projects", cmd)  # hooks and the sandbox count from the root of the copy


class TestOwnReport(Start):
    def test_codex_of_any_role_writes_its_report_and_no_other(self):
        for role, more in (("lead", {}), ("worker", {"scope": "projects/demo-a/x", "done": "a test"}), ("research", {})):
            run, _, argv = self.launch("codex", role, **more)
            own = str(self.paths.state / "reports" / f"{run['run_id']}.md")
            rights = next(a for a in argv if "writable_roots" in a or a.startswith("permissions.reader="))
            open_ = re.findall(r'"([^"]+)"="write"', rights) if role == "research" else json.loads(rights.split("=", 1)[1])
            reports = {p for p in open_ if "/reports" in p}
            self.assertEqual(reports, {own, own[:-3] + "-sources.md"} if role == "research" else {own}, role)


class TestResearch(Start):
    def test_the_list_of_sources_is_open_where_the_loader_writes_it(self):
        """The brief tells to write it with fetch.py --found, and the sandbox refused: "Operation not permitted"."""
        sys.path.insert(0, str(td.REPO / "tools/fetch"))
        import fetch
        for agent in ("antigravity", "codex"):
            run, cmd, argv = self.launch(agent, "research")
            own = str(fetch.sources({"UML_STATE": str(self.paths.state), "UML_RUN": run["run_id"]}))
            if agent == "codex":
                self.assertIn(f'"{own}"="write"', next(w for w in argv if w.startswith("permissions.reader=")))
                continue
            allow = json.loads(Path(self.value(argv, "--settings")).read_text())["permissions"]["allow"]
            self.assertTrue({f"write_file({own})", f"read_file({own})"} <= set(allow))
            self.assertIn(own, next(w for w in argv if w.startswith("UML_READS=")).split("=", 1)[1].split(os.pathsep))

    def test_only_its_report(self):
        (self.hub / "work/_template").mkdir(parents=True)
        (self.hub / "work/_template/research.md").write_text((td.REPO / "work/_template/research.md").read_text())
        for agent in agents.DEFAULTS:
            run, cmd, _ = self.launch(agent, "research")
            self.assertEqual(run["scope_paths"], [])
            brief = Path(run["brief"]).read_text()
            self.assertIn(run["report"], brief)
            self.assertNotIn("{{", brief)
            self.assertIn("UML_REPORT=", cmd)
            self.assertNotIn("/repo/.git", cmd.split("UML_READS=")[0] + cmd.split(" agy ")[-1])  # it may be read, not written
            with self.assertRaisesRegex(core.DispatchError, "nothing to merge"):
                core.cmd_merge(self.sh, self.paths, run["run_id"])

    def test_codex_reads_its_copy_and_git_even_inside_the_state_folder(self):
        """The person may keep copies there: what is closed around them must not close them."""
        self.copy = self.paths.state / "copies/one"
        self.copy.mkdir(parents=True)
        (self.copy / ".git").write_text(f"gitdir: {self.paths.state}/clones/x/.git/worktrees/one\n")
        (self.paths.state / "clones").mkdir()
        self.sh.wt_path = str(self.copy)
        _, _, argv = self.launch("codex", "research")
        rights = next(w for w in argv if w.startswith("permissions.reader="))
        for path, how in ((self.paths.state / "copies", "deny"), (self.copy, "write"), (self.paths.state / "clones", "deny"), (self.paths.state / "clones/x/.git", "read")):
            self.assertIn(f'"{path}"="{how}"', rights)

    def test_codex_may_read_what_its_brief_names(self):
        """A lead asks another model to look at its plan: the plan lies in the closed state folder."""
        (self.paths.state / "plans").mkdir(parents=True, exist_ok=True)
        plan, other = self.paths.state / "plans/one.md", self.paths.state / "plans/two.md"
        for p in (plan, other):
            p.write_text("x")
        self.task.write_text(f"Read the plan `{plan}`. The state folder is {self.paths.state}, the home is {Path.home()}.")
        _, _, argv = self.launch("codex", "research")
        rights = next(w for w in argv if w.startswith("permissions.reader="))
        self.assertIn(f'"{plan}"="read"', rights)
        self.assertIn(f'"{self.paths.state / "plans"}"="deny"', rights)
        for closed in (other, self.paths.state, Path.home()):
            self.assertNotIn(f'"{closed}"="read"', rights)

    def test_antigravity_stays_in_the_sandbox(self):
        run, _, argv = self.launch("antigravity", "research")
        data = json.loads(Path(self.value(argv, "--settings")).read_text())
        self.assertEqual((data["agentMode"], data["enableTerminalSandbox"], data["toolPermission"]), ("", True, "proceed-in-sandbox"))
        allow, deny = data["permissions"]["allow"], data["permissions"]["deny"]
        self.assertEqual({a for a in allow if a.startswith("write_file")}, {f"write_file({p})" for p in (run["status_file"], run["report"], run["report"][:-3] + "-sources.md")})
        self.assertFalse([a for a in allow if a.startswith(("read_url", "command", "unsandboxed"))], "the network would open for commands")
        self.assertFalse([a for a in allow if str(self.paths.state) + ")" in a or "/reports)" in a])
        self.assertIn(f"write_file({self.copy})", deny)

    def test_scope_is_refused(self):
        with self.assertRaisesRegex(core.DispatchError, "research"):
            self.launch(role="research", scope="projects/demo-a")


class TestWatch(Start):
    def setUp(self):
        super().setUp()
        self.terms = {"own_1": {"handle": "own_1", "paneKey": "tab1:leaf1"}}
        self.seen = {}

    def events(self, agent=None, now=1000.0):
        snap = {"terminals": self.terms, "agents": [{"paneKey": "tab1:leaf1", **agent}] if agent else []}
        return core.detect_events(self.paths, snap, self.seen, now)

    def test_done_by_agent_keeps_the_last_message(self):
        run, _, _ = self.launch("codex")
        out = self.events({"state": "done", "lastAssistantMessage": "**Done**\n- all of it"})
        self.assertIn("agent done", out[0])
        self.assertIn("**Done**\n- all of it\n", (self.paths.state / "reports" / f"{run['run_id']}.md").read_text())
        self.assertEqual(self.events({"state": "done"}), [])

    def test_the_agents_own_report_outlives_its_last_message(self):
        path = self.paths.state / "reports/r9.md"
        path.parent.mkdir(parents=True)
        path.write_text("# Plan\nten steps\n")
        for said in ("Done, see the plan.", "Fixed one more."):
            core.reports.keep(path, said)
        self.assertTrue(path.read_text().startswith("# Plan\nten steps\n"))
        self.assertIn("Fixed one more.", path.read_text())
        self.assertNotIn("see the plan", path.read_text(), "only the last message is kept")

    def test_research_report_is_not_overwritten(self):
        run, _, _ = self.launch("codex", "research")
        Path(run["report"]).write_text("the report\n")
        self.events({"state": "done", "lastAssistantMessage": "finished"})
        self.assertEqual(Path(run["report"]).read_text(), "the report\n")

    def test_done_by_status_when_the_terminal_knows_nothing(self):
        run, _, _ = self.launch("antigravity")
        self.assertEqual(self.events(), [])
        self.write_status(run["run_id"], state="done", nothing_to_ship="report")
        self.assertIn("agent done", self.events()[0])
        self.assertEqual(self.events(), [])

    def test_agent_missing_in_its_terminal_is_told_once(self):
        self.launch("antigravity")
        self.assertEqual(self.events(now=1000), [])
        self.assertEqual(self.events(now=1100), [])
        self.assertIn("no agent seen in the terminal", self.events(now=1200)[0])
        self.assertEqual(self.events(now=1300), [])
        self.events({"state": "working", "updatedAt": 1400_000}, now=1400)
        self.assertEqual(self.events(now=1500), [])
        self.assertIn("no agent seen", self.events(now=1700)[0])  # it closed later


if __name__ == "__main__":
    unittest.main()
