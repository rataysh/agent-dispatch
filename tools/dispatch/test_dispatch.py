"""Tests of the dispatcher: Orca and other agents' scripts are fake, git in merge is real, in a temporary repository."""
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "testdata")]
import demo  # noqa: E402
import dispatch_core as core  # noqa: E402
import cards  # noqa: E402


core.targets.use(demo.book())  # the publishing places in this process are made up


class FakeShell(core.Shell):
    """orca — by a table of answers; resources.py and worktree/new are fake; git and sh are real."""

    def __init__(self, wt_path="/tmp/wt"):
        super().__init__(orca_bin="ORCA")
        self.calls, self.terminals, self.agents = [], [], []
        self.resources_code, self.wt_path, self.orca_fail = 0, wt_path, False

    def run(self, argv, cwd=None, timeout=120, env=None):
        self.calls.append(list(argv))
        if argv[0] == "ORCA":
            if self.orca_fail:
                return 1, "", "connect ECONNREFUSED"
            return 0, json.dumps({"ok": True, "result": self.orca_result(argv[1:-1])}), ""
        if argv[-1] == "check" and argv[1].endswith("resources.py"):
            return self.resources_code, "" if self.resources_code == 0 else "low memory: 1 GB", ""
        if argv[0].endswith("worktree/new"):
            name = argv[argv.index("--name") + 1]
            return 0, json.dumps({"path": self.wt_path, "branch": f"run/{name}"}), ""
        return super().run(argv, cwd=cwd, timeout=timeout, env=env)

    def orca_result(self, args):
        if args[:2] == ["terminal", "create"]:
            return {"terminal": {"handle": "term_1", "paneKey": "tab1:leaf1"}}
        if args[:2] == ["terminal", "list"]:
            return {"terminals": self.terminals}
        if args[:2] == ["agent", "list"]:
            return {"agents": self.agents}
        return {}

    def orca_calls(self, sub):
        return [c for c in self.calls if c[0] == "ORCA" and c[1:3] == sub]


class Base(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ)  # a lead runs these tests too: its UML_ROLE and scope are not their business
        env.start()
        self.addCleanup(env.stop)
        for key in [k for k in os.environ if k.startswith("UML_")]:
            del os.environ[key]
        os.environ["UML_TERMINALS"] = "orca"  # the fake here is Orca, whatever the default in hub.json is
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.hub = root / "hub"
        (self.hub / "projects" / "demo-a").mkdir(parents=True)
        (self.hub / "tools" / "dispatch").mkdir(parents=True)
        (self.hub / "tools" / "agent-hooks").mkdir(parents=True)
        (self.hub / "tools" / "worktree").mkdir(parents=True)
        (self.hub / "tools" / "dispatch" / "agent-settings.json").write_text('{"hooks": {}}')
        (self.hub / "tools" / "agent-hooks" / "resources.py").write_text("")
        (self.hub / "tools" / "worktree" / "new").write_text("")
        (self.hub / "projects" / "demo-a" / "PROJECT.md").write_text(
            "---\nkind: web\nchecks: npm test\nskills_off: [playtest, ui-check]\n---\nDemo A.\n")
        self.task = root / "task.md"
        self.task.write_text("Make a \"storm\" mode.")
        self.paths = core.Paths(state=root / "state", hub=self.hub)
        self.sh = FakeShell()

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, **kw):
        return core.cmd_start(self.sh, self.paths, kw.get("project", "demo-a"), "Storm", str(self.task),
                              kw.get("role", "lead"), "main", kw.get("scope"), kw.get("done"), kw.get("outside"))

    def write_status(self, run_id, **kv):
        lines = {"updated": "2026-12-17T10:00", "state": "active", "needs_owner": "none", "shipped": "none",
                 "running": "0", "next": "go on", **kv}
        (self.paths.status / f"{run_id}.md").write_text("".join(f"{k}: {v}\n" for k, v in lines.items()))


REPO = Path(__file__).resolve().parents[2]


class TestCard(unittest.TestCase):
    def test_comments_quotes_and_lists(self):
        card = core.parse_card(
            "---\n# a heading comment\nkind: web            # type: web | unity\n"
            "validate: false     # a comment\n"
            "checks: \"npm test && echo '#1' # not a comment\"   # and this is a comment\n"
            "reviewer: none#no space — not a comment\n"
            "skills_off: [playtest, \"ui-check\"]   # a list\n"
            "sparse_extra:\n  - docs/a   # a folder\n  - 'b c'\nempty: []\n---\nchecks: the body is not the header\n")
        self.assertEqual(card, {"kind": "web", "validate": False,
                              "checks": "npm test && echo '#1' # not a comment",
                              "reviewer": "none#no space — not a comment",
                              "skills_off": ["playtest", "ui-check"], "sparse_extra": ["docs/a", "b c"], "empty": []})

    def test_real_template_header(self):
        card = core.parse_card((REPO / "work" / "_template" / "PROJECT.md").read_text())
        self.assertEqual(card["kind"], "web")
        self.assertNotIn("ship_alone", card)
        self.assertEqual(card["checks"], "python3 -m unittest discover tools")
        self.assertEqual(card["reviewer"], "codex")
        self.assertEqual((card["strictness"], card["validate"], card["publish"], card["workspace"]),
                         ("draft", False, "none", "light"))
        self.assertEqual(cards.card_problems(card), [])
        self.assertEqual((card["skills_off"], card["sparse_extra"]), ([], []))

    def test_one_parser_for_dispatch_and_worktree(self):
        sys.path.insert(0, str(REPO / "tools" / "worktree"))
        import worktree  # noqa: E402
        text = "---\nsparse_extra: [docs/x]   # a comment\nchecks: \"a # b\"\n---\n"
        self.assertEqual(worktree.sparse_extra(text), ["docs/x"])
        self.assertIs(worktree.parse_card, core.parse_card)


    def test_parse_header(self):
        card = core.parse_card("---\nkind: unity\nvalidate: false\nchecks: \"npm test && npm run build\"\n"
                           "skills_off: [a, 'b']\n---\ntext: no\n")
        self.assertEqual(card, {"kind": "unity", "validate": False, "checks": "npm test && npm run build",
                              "skills_off": ["a", "b"]})

    def test_no_header(self):
        self.assertEqual(core.parse_card("# just text\nkind: web"), {})


class TestStart(Base):
    def test_start_launches_agent_with_settings_brief_and_env(self):
        run = self.start()
        self.assertEqual(run["state"], "running")
        self.assertEqual(run["terminal"], "term_1")
        self.assertEqual(run["pane"], "tab1:leaf1")
        saved = json.loads((self.paths.runs / f"{run['run_id']}.json").read_text())
        self.assertEqual(saved["branch"], f"run/{run['run_id']}")
        create = self.sh.orca_calls(["terminal", "create"])[0]
        self.assertIn("path:/tmp/wt", create)
        cmd = create[create.index("--command") + 1]
        self.assertTrue(cmd.startswith("cd projects/demo-a && "))
        for var in ("UML_RUN=", "UML_ROLE=lead", "UML_STATUS=", "UML_BRIEF=", "UML_HUB=/tmp/wt"):
            self.assertIn(var, cmd)
        self.assertIn("--model opus --effort medium", cmd)
        self.assertNotIn("bypassPermissions", cmd)
        self.assertNotIn("dangerously", cmd)
        self.assertNotIn("--add-dir", cmd)  # the trust screen of a new folder hangs the agent
        argv = shlex.split(cmd.split("&& ", 1)[1])
        settings = Path(argv[argv.index("--settings") + 1])
        self.assertEqual(json.loads(settings.read_text())["skillOverrides"], {"playtest": "off", "ui-check": "off"})
        self.assertEqual(json.loads(settings.read_text())["permissions"]["additionalDirectories"],
                         ["/tmp/wt", str(self.paths.state)])
        pointer = argv[-1]
        self.assertIn(run["brief"], pointer)
        self.assertNotIn("\n", pointer)
        brief = Path(run["brief"]).read_text()
        self.assertIn("Make a \"storm\" mode.", brief)
        self.assertIn(run["status_file"], brief)
        self.assertIn("work/problems/", brief)
        self.assertIn("Brief of a project lead", brief)  # the fallback text: there is no template

    def test_template_used_when_present(self):
        tpl = self.hub / "work" / "_template"
        tpl.mkdir(parents=True)
        (tpl / "worker.md").write_text("# Worker {{PROJECT}}\nrules\n")  # upper case is understood too
        run = self.start(role="worker", scope="projects/demo-a/src", done="the test is green")
        brief = Path(run["brief"]).read_text()
        self.assertTrue(brief.startswith("# Worker demo-a\nrules"))
        self.assertIn("UML_ROLE=worker", self.sh.orca_calls(["terminal", "create"])[0][-2])

    def test_resources_refusal_stops_before_worktree(self):
        self.sh.resources_code = 1
        with self.assertRaisesRegex(core.DispatchError, "low memory"):
            self.start()
        self.assertFalse([c for c in self.sh.calls if c[0].endswith("worktree/new")])
        self.assertEqual(core.load_runs(self.paths), [])

    def test_missing_other_agents_files_give_clear_errors(self):
        (self.hub / "tools" / "worktree" / "new").unlink()
        with self.assertRaisesRegex(core.DispatchError, "tools/worktree/new.*sparse copies"):
            self.start()
        (self.hub / "tools" / "agent-hooks" / "resources.py").unlink()
        with self.assertRaisesRegex(core.DispatchError, "resources.py.*the resource check"):
            self.start()

    def test_unknown_project(self):
        with self.assertRaisesRegex(core.DispatchError, "no project"):
            self.start(project="nope")

    def test_orca_failure_marks_run(self):
        self.sh.orca_fail = True
        with self.assertRaises(core.DispatchError):
            self.start()
        self.assertEqual(core.load_runs(self.paths)[0]["state"], "failed")
        self.assertIn("failed", core.FINISHED_RUN_STATES)


class TestStartWaitsForOrca(Base):
    """Orca learns about a new copy with a delay: terminal create is repeated only on selector_not_found."""

    def setUp(self):
        super().setUp()
        self.now, self.sleeps = 0.0, []

    def sleep(self, sec):
        self.sleeps.append(sec)
        self.now += sec

    def launch(self, errors):
        """errors — codes of terminal create refusals in order; after them Orca answers with success."""
        errors, real_run = iter(errors), self.sh.run

        def run(argv, **kw):
            res = real_run(argv, **kw)
            code = next(errors, None) if argv[:3] == ["ORCA", "terminal", "create"] else None
            return (1, json.dumps({"ok": False, "error": {"code": code}}), "") if code else res

        self.sh.run = run
        return core.cmd_start(self.sh, self.paths, "demo-a", "Storm", str(self.task),
                              clock=lambda: self.now, sleep=self.sleep)

    def creates(self):
        return len(self.sh.orca_calls(["terminal", "create"]))

    def test_no_pause_when_orca_sees_copy(self):
        self.assertEqual(self.launch([])["state"], "running")
        self.assertEqual((self.creates(), self.sleeps), (1, []))

    def test_success_after_several_refusals(self):
        run = self.launch(["selector_not_found"] * 3)
        self.assertEqual((run["state"], run["terminal"]), ("running", "term_1"))
        self.assertEqual((self.creates(), self.sleeps), (4, [1.0] * 3))

    def test_other_error_is_not_retried(self):
        with self.assertRaisesRegex(core.DispatchError, "runtime_error"):
            self.launch(["selector_not_found", "runtime_error"])
        self.assertEqual((self.creates(), self.sleeps), (2, [1.0]))
        self.assertEqual(core.load_runs(self.paths)[0]["state"], "failed")

    def test_ceiling_names_left_copy(self):
        with self.assertRaisesRegex(core.DispatchError, "30 s.*orca repo add.*the copy stays: /tmp/wt"):
            self.launch(["selector_not_found"] * 1000)
        self.assertEqual((self.creates(), self.now), (31, 30.0))
        run = core.load_runs(self.paths)[0]
        self.assertEqual(run["state"], "failed")
        self.assertIn("/tmp/wt", run["error"])


class TestRunStates(unittest.TestCase):
    def test_one_list_in_contract_dispatch_and_gc(self):
        data = json.loads((REPO / "tools" / "dispatch" / "run-states.json").read_text())
        self.assertEqual(list(core.FINISHED_RUN_STATES), data["finished"])
        self.assertEqual(data["finished"], ["done", "stopped", "merged", "failed", "finished", "cancelled", "rejected"])
        contract = (REPO / "tools" / "dispatch" / "CONTRACT.md").read_text()
        self.assertIn("`" + "|".join(data["finished"]) + "`", contract)
        self.assertIn("`" + "|".join(data["active"]) + "`", contract)
        sys.path.insert(0, str(REPO / "tools" / "worktree-gc"))
        import rules  # noqa: E402
        self.assertEqual(set(rules.FINISHED_RUN_STATES), set(data["finished"]))
        src = (REPO / "tools" / "dispatch" / "dispatch_core.py").read_text()
        for st in re.findall(r'state="(\w+)"|"state": "(\w+)"', src):
            st = st[0] or st[1]
            self.assertIn(st, data["active"] + data["finished"], f"dispatch writes state {st} that is not in the list")


class TestRealTemplates(Base):
    """The real work/_template/lead.md and worker.md: all marks are filled, the task is in its place."""

    def setUp(self):
        super().setUp()
        tpl = self.hub / "work" / "_template"
        tpl.mkdir(parents=True)
        for n in ("lead.md", "worker.md"):
            (tpl / n).write_text((REPO / "work" / "_template" / n).read_text())

    def test_lead(self):
        run = self.start()
        brief = Path(run["brief"]).read_text()
        self.assertNotIn("{{", brief)
        self.assertIn("Lead of project demo-a · Storm", brief)
        self.assertEqual(brief.count("Make a \"storm\" mode."), 1)
        self.assertIn(run["branch"], brief)
        self.assertIn("$UML_HUB/tools/dispatch/dispatch", brief)

    def test_worker_role_with_scope_and_done(self):
        run = self.start(role="worker", scope="projects/demo-a/src/storm/", done="the storm test is green")
        brief = Path(run["brief"]).read_text()
        self.assertNotIn("{{", brief)
        self.assertIn("**Write only in:** projects/demo-a/src/storm/.", brief)
        self.assertIn("**Done when:** the storm test is green", brief)
        self.assertEqual(brief.count("Make a \"storm\" mode."), 1)
        cmd = self.sh.orca_calls(["terminal", "create"])[0][-2]
        self.assertIn("UML_ROLE=worker", cmd)

    def test_unknown_mark_is_refused(self):
        (self.hub / "work" / "_template" / "lead.md").write_text("# {{project}} {{nope}}\n")
        with self.assertRaisesRegex(core.DispatchError, r"unknown marks \{\{nope\}\}"):
            self.start()

    def test_task_text_is_not_expanded(self):
        self.task.write_text("in the task {{project}} stays as it is")
        brief = Path(self.start()["brief"]).read_text()
        self.assertIn("in the task {{project}} stays as it is", brief)


class TestStatusSendStop(Base):
    def test_status_lines(self):
        run = self.start()
        self.sh.terminals = [{"handle": "term_1", "tabId": "tab1", "leafId": "leaf1", "worktreePath": "/tmp/wt"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": "waiting", "kind": "terminal"}]
        self.write_status(run["run_id"], state="blocked", next="waiting for an answer", needs_owner="pay? · yes/no · no")
        line = core.cmd_status(self.sh, self.paths)[1]
        self.assertIn("demo-a · Storm · agent: waiting · state: blocked · next: waiting for an answer · waits for the owner", line)

    def test_status_gone_terminal_and_no_status(self):
        self.start()
        line = core.cmd_status(self.sh, self.paths)[1]
        self.assertIn("agent: no terminal · state: no status", line)

    def test_send_uses_terminal_send(self):
        run = self.start()
        core.cmd_send(self.sh, self.paths, run["run_id"], "hello")
        c = self.sh.orca_calls(["terminal", "send"])[0]
        self.assertEqual(c[3:], ["--terminal", "term_1", "--text", "hello", "--enter", "--json"])

    def test_stop(self):
        run = self.start()
        core.cmd_stop(self.sh, self.paths, run["run_id"])
        self.assertTrue(self.sh.orca_calls(["terminal", "close"]))
        self.assertEqual(core.load_run(self.paths, run["run_id"])["state"], "stopped")
        self.assertEqual(core.cmd_status(self.sh, self.paths), ["dispatcher: not named · watcher: none", "No runs."])

    def test_unknown_run(self):
        with self.assertRaisesRegex(core.DispatchError, "no run"):
            core.cmd_send(self.sh, self.paths, "x", "y")


class TestInbox(Base):
    def test_empty(self):
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you."])

    def test_numbers_are_permanent_and_answer_closes(self):
        a = self.start()
        b = self.start()
        self.write_status(a["run_id"], needs_owner="paid voice-over ~$3 · yes / no · turn it on for 5 videos")
        self.write_status(b["run_id"], needs_owner="do: accept the agreement in Play Console")
        out = core.cmd_inbox(self.paths)
        self.assertEqual(out, ["## Waiting for you (2)",
                               "**1** · decide · demo-a: paid voice-over ~$3 → go 1: turn it on for 5 videos",
                               "**2** · do · demo-a: accept the agreement in Play Console"])
        self.assertEqual(core.cmd_inbox(self.paths), out)  # a repeat does not change the numbers

        it = core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual(it["status"], "answered")
        sent = self.sh.orca_calls(["terminal", "send"])[-1]
        self.assertIn("yes, do as recommended: turn it on for 5 videos", sent[sent.index("--text") + 1])
        with self.assertRaisesRegex(core.DispatchError, "already answered"):
            core.cmd_answer(self.sh, self.paths, 1, "once more")
        # the lead's status is still old — the number does not open again
        self.assertEqual(core.cmd_inbox(self.paths)[0], "## Waiting for you (1)")
        # a new question — a new number, neither 1 nor 2
        self.write_status(a["run_id"], needs_owner="another question · a/b · a")
        self.assertIn("**3** · decide · demo-a: another question → go 3: a", core.cmd_inbox(self.paths))

    def test_withdrawn_when_lead_clears_question(self):
        a = self.start()
        self.write_status(a["run_id"], needs_owner="question · yes/no · yes")
        core.cmd_inbox(self.paths)
        self.write_status(a["run_id"], needs_owner="none")
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you."])
        with self.assertRaisesRegex(core.DispatchError, "withdrawn by the lead"):
            core.cmd_answer(self.sh, self.paths, 1, "yes")
        with self.assertRaisesRegex(core.DispatchError, "no question 9"):
            core.cmd_answer(self.sh, self.paths, 9, "yes")

    def test_finished_run_question_stays_until_answered(self):
        a = self.start()
        b = self.start()
        self.write_status(a["run_id"], state="done", needs_owner="approve the look of the animals · yes/no · yes")
        self.write_status(b["run_id"], state="done", needs_owner="do: look at the animals")
        for rid, state in ((a["run_id"], "merged"), (b["run_id"], "done")):
            run = core.load_run(self.paths, rid)
            run["state"] = state
            core.save_run(self.paths, run)
        out = core.cmd_inbox(self.paths)
        self.assertEqual(out, ["## Waiting for you (2)",
                               "**1** · decide · demo-a: approve the look of the animals → go 1: yes",
                               "**2** · do · demo-a: look at the animals"])
        self.assertEqual(core.cmd_inbox(self.paths), out)  # the numbers are permanent
        # the finished lead's terminal is already gone — an answer still closes the number
        self.sh.orca_fail = True
        it = core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual((it["status"], it["delivered"]), ("answered", False))
        self.sh.orca_fail = False
        self.assertEqual(core.cmd_inbox(self.paths), ["## Waiting for you (1)", "**2** · do · demo-a: look at the animals"])

    def wrongly_withdrawn(self):
        """Question 1 is marked "withdrawn" in asks.json, though needs_owner in the status is the same."""
        a = self.start()
        self.write_status(a["run_id"], state="done", needs_owner="approve the look · yes/no · yes")
        core.cmd_inbox(self.paths)
        data = json.loads(self.paths.asks.read_text())
        data["items"][0].update(status="withdrawn", closed=core.now_iso())
        self.paths.asks.write_text(json.dumps(data))
        return a

    def test_answer_delivers_when_needs_owner_unchanged(self):
        self.wrongly_withdrawn()
        it = core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertEqual((it["n"], it["status"]), (1, "answered"))
        sent = self.sh.orca_calls(["terminal", "send"])[-1]
        self.assertIn("yes, do as recommended: yes", sent[sent.index("--text") + 1])
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you."])

    def test_closed_question_not_reopened_under_new_number(self):
        self.wrongly_withdrawn()
        self.assertEqual(core.cmd_inbox(self.paths), ["## Waiting for you (1)",
                                                      "**1** · decide · demo-a: approve the look → go 1: yes"])
        self.assertEqual(json.loads(self.paths.asks.read_text())["next"], 2)

    def test_missing_status_does_not_withdraw(self):
        a = self.start()
        self.write_status(a["run_id"], needs_owner="question · yes/no · yes")
        core.cmd_inbox(self.paths)
        (self.paths.status / f"{a['run_id']}.md").unlink()  # the status is being rewritten / not available
        self.assertEqual(core.cmd_answer(self.sh, self.paths, 1, "yes")["status"], "answered")
        self.assertTrue(self.sh.orca_calls(["terminal", "send"]))

    def test_answer_not_closed_when_send_fails(self):
        a = self.start()
        self.write_status(a["run_id"], needs_owner="question · yes/no · yes")
        core.cmd_inbox(self.paths)
        self.sh.orca_fail = True
        with self.assertRaises(core.DispatchError):
            core.cmd_answer(self.sh, self.paths, 1, "yes")
        self.sh.orca_fail = False
        core.cmd_answer(self.sh, self.paths, 1, "yes")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class TestWatch(Base):
    def watch(self, timeout=3300):
        clock, err, wall0 = Clock(), io.StringIO(), time.time()
        code = core.cmd_watch(self.sh, self.paths, timeout=timeout, interval=20, clock=clock, sleep=clock.sleep, err=err,
                              wall=lambda: wall0 + clock.t)
        return code, err.getvalue(), clock.t

    def live(self, state):
        self.sh.terminals = [{"handle": "term_1", "tabId": "tab1", "leafId": "leaf1"}]
        self.sh.agents = [{"paneKey": "tab1:leaf1", "state": state, "kind": "terminal",
                           "lastAssistantMessage": "Finished, the branch is ready to merge"}]

    def test_alive_before_timeout(self):
        code, err, t = self.watch(timeout=200)
        self.assertEqual(code, 2)
        self.assertIn("I am alive", err)
        self.assertLessEqual(t, 200 - 60)

    def test_state_change_wakes_once(self):
        run = self.start()
        self.live("working")
        code, err, _ = self.watch(timeout=200)
        self.assertIn("I am alive", err)
        self.live("done")
        code, err, _ = self.watch()
        self.assertEqual(code, 2)
        self.assertIn(f"{run['run_id']} (demo-a): agent done — Finished", err)
        self.assertNotIn("I am alive", err)  # an event and "I am alive" are different wake-ups
        code, err, _ = self.watch(timeout=200)  # the same state does not wake
        self.assertIn("I am alive", err)
        self.assertNotIn("done", err)

    def test_new_needs_owner_and_gone_terminal(self):
        run = self.start()
        self.live("working")
        self.write_status(run["run_id"], needs_owner="money? · yes/no · no")
        code, err, _ = self.watch()  # the turn still goes on: the question waits for its end, but no longer than 2 minutes
        self.assertIn("new question: **1** · decide · demo-a: money?", err)
        self.sh.terminals, self.sh.agents = [], []
        code, err, _ = self.watch()
        self.assertIn("the agent's terminal is gone", err)
        code, err, _ = self.watch(timeout=200)
        self.assertNotIn("is gone", err)

    def test_single_watcher(self):
        import fcntl
        self.paths.ensure()
        with open(self.paths.state / "watch.lock", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            code, err, _ = self.watch()
        self.assertEqual((code, err), (0, ""))

    def test_orca_down_reported_once(self):
        self.sh.orca_fail = True
        code, err, _ = self.watch()
        self.assertIn("Orca has not answered", err)
        code, err, _ = self.watch(timeout=200)
        self.assertIn("I am alive", err)



class TestClaim(Base):
    """The owner's words name the dispatcher (dispatcher.json), the watcher compares itself with it."""

    def watch(self, session, timeout=200, sleep_hook=None):
        clock, err = Clock(), io.StringIO()

        def sleep(s):
            clock.sleep(s)
            if sleep_hook:
                sleep_hook(clock.t)
        code = core.cmd_watch(self.sh, self.paths, timeout=timeout, interval=20, clock=clock, sleep=sleep,
                              err=err, session=session)
        return code, err.getvalue(), clock.t

    def test_claim_phrases(self):
        for p in ("/dispatch", "/dispatch do it", "You are the dispatcher", "you are the dispatcher.", "NOW YOU ARE THE DISPATCHER!",
                  "now you are the dispatcher, start a lead", "be the dispatcher", "  be  the dispatcher\nand more",
                  "I started a new chat. Now I test from the phone. Now you are the dispatcher. Check that it works.",
                  "Hello!\nyou are the dispatcher", "ok take the dispatcher role on yours]", "Take on the role of the dispatcher",
                  "assume the role of dispatcher", "ok, you're the dispatcher now", "all right, become the dispatcher",
                  "Take the dispatcher role. What is in the backlog?"):
            self.assertTrue(core.is_claim(p), p)
        for p in ("", None, "who is the dispatcher?", "the dispatcher broke", "/dispatcher", "you are not the dispatcher",
                  "/dispatchx", "you are the dispatcherish", "do not be the dispatcher", "You are the dispatcher?", "Why are you the dispatcher?",
                  "ask: are you the dispatcher", "are you the dispatcher? check", "I thought you are the dispatcher",
                  "do not take the dispatcher role", "take the dispatcher role?", "ok, who is the dispatcher?",
                  "And update the skill so that a request like take the dispatcher role works too."):
            self.assertFalse(core.is_claim(p), p)

    def test_other_dispatcher_exits_at_once(self):
        core.write_dispatcher(self.paths, "B", "/hub")
        code, err, t = self.watch("C")
        self.assertEqual((code, err, t), (0, "", 0))
        self.assertFalse((self.paths.state / "watcher.json").exists())

    def test_ordinary_chat_does_not_become_the_dispatcher(self):
        self.assertEqual(self.watch("A"), (0, "", 0))
        self.assertIsNone(core.read_dispatcher(self.paths))
        core.write_dispatcher(self.paths, "A")
        self.assertIn("I am alive", self.watch("A")[1])
        self.assertFalse(self.paths.watcher.exists())  # it left and cleaned up after itself

    def test_no_session_keeps_old_behaviour(self):
        core.write_dispatcher(self.paths, "B")
        code, err, _ = self.watch(None)
        self.assertIn("I am alive", err)
        self.assertEqual(core.read_dispatcher(self.paths)["session_id"], "B")

    def test_replaced_watcher_leaves_quietly_within_a_second(self):
        core.write_dispatcher(self.paths, "A")

        def claim_b(t):
            if t >= 45 and core.read_dispatcher(self.paths)["session_id"] == "A":
                core.write_dispatcher(self.paths, "B")
        code, err, t = self.watch("A", timeout=3300, sleep_hook=claim_b)
        self.assertEqual((code, err), (0, ""))
        self.assertLessEqual(t, 46)
        import fcntl
        with open(self.paths.state / "watch.lock", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # the lock is free

    def hold_lock(self, session):
        import fcntl
        self.paths.ensure()
        f = open(self.paths.state / "watch.lock", "a+")
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        core.write_json(self.paths.watcher, {"session_id": session, "pid": os.getpid()})
        return f

    def test_new_dispatcher_waits_for_old_lock(self):
        core.write_dispatcher(self.paths, "B")
        f = self.hold_lock("A")

        def release(t):
            if t >= 5 and not f.closed:
                f.close()
        code, err, t = self.watch("B", sleep_hook=release)
        self.assertIn("I am alive", err)
        self.assertGreaterEqual(t, 5)

    def test_new_dispatcher_gives_up_after_30s(self):
        core.write_dispatcher(self.paths, "B")
        f = self.hold_lock("A")
        self.addCleanup(f.close)
        code, err, t = self.watch("B")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(30 <= t <= 31, t)

    def test_same_chat_second_watcher_exits_at_once(self):
        core.write_dispatcher(self.paths, "B")
        f = self.hold_lock("B")
        self.addCleanup(f.close)
        self.assertEqual(self.watch("B"), (0, "", 0))

    def test_status_first_line(self):
        core.write_json(self.paths.dispatcher, {"session_id": "0123456789abcdef", "cwd": "/hub",
                                                "since": "2026-12-17T10:05:00+03:00"})
        f = self.hold_lock("0123456789abcdef")
        self.addCleanup(f.close)
        line = core.cmd_status(self.sh, self.paths)[0]
        self.assertEqual(line, f"dispatcher: 01234567 · since 17.12 10:05 · watcher: works ({os.getpid()})")
        core.write_json(self.paths.watcher, {"session_id": "x", "pid": 999999})
        self.assertTrue(core.cmd_status(self.sh, self.paths)[0].endswith("watcher: none"))

class TestRecover(Base):
    def test_lost_undelivered_and_stray(self):
        a = self.start()
        b = self.start()
        self.write_status(b["run_id"], state="done")
        self.sh.terminals = [{"handle": "term_9", "worktreePath": "/tmp/wt", "title": "x"}]
        out = "\n".join(core.cmd_recover(self.sh, self.paths))
        self.assertIn("## Lost (2)", out)
        self.assertIn(f"{b['run_id']} (demo-a): the lead finished, but it is not in main", out)
        self.assertIn("term_9", out)
        self.assertIn(a["run_id"], out)

    def test_all_good(self):
        self.start()
        self.sh.terminals = [{"handle": "term_1", "worktreePath": "/tmp/wt"}]
        self.assertIn("All in order", core.cmd_recover(self.sh, self.paths)[0])


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


class MergeBase(Base):
    """Real git: origin, the main copy `repo`, the run's copy `wt`."""
    words = demo.WORDS
    files = demo.FILES  # descriptions of this workshop's publishing places

    def setUp(self):
        super().setUp()
        root = Path(self.tmp.name)
        self.origin = root / "origin.git"
        git(root, "init", "--bare", "-b", "main", str(self.origin))
        self.repo = root / "repo"
        git(root, "clone", str(self.origin), str(self.repo))
        for k, v in (("user.email", "t@t"), ("user.name", "t"), ("commit.gpgsign", "false")):
            git(self.repo, "config", k, v)
        (self.repo / "projects" / "demo-a").mkdir(parents=True)
        (self.repo / "projects" / "demo-a" / "PROJECT.md").write_text("---\nkind: web\nchecks: test -f ok.txt\n---\n")
        (self.repo / "projects" / "demo-a" / "ok.txt").write_text("ok\n")
        (self.repo / "a.txt").write_text("a\n")
        demo.connect(self.repo, self.files, self.words)
        git(self.repo, "checkout", "-b", "main")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", "init")
        git(self.repo, "push", "origin", "main")
        self.wt = root / "wt"
        git(self.repo, "worktree", "add", "-b", "run/x", str(self.wt))
        self.run_rec = {"run_id": "x", "project": "demo-a", "title": "t", "role": "lead", "branch": "run/x",
                        "worktree": str(self.wt), "terminal": "term_1", "state": "running", "scope_paths": ["."],
                        "scope_outside": "the test edits the root too"}
        self.paths.ensure()
        core.save_run(self.paths, self.run_rec)
        self.paths.hub = self.repo  # local main is in the main copy

    def commit(self, cwd, name, text):
        (Path(cwd) / name).write_text(text)
        git(cwd, "add", "-A")
        git(cwd, "commit", "-m", name)

    def other_push(self, name, text):
        other = Path(self.tmp.name) / "other"
        if not other.exists():
            git(self.tmp.name, "clone", str(self.origin), str(other))
            for k, v in (("user.email", "o@o"), ("user.name", "o")):
                git(other, "config", k, v)
        git(other, "pull", "--ff-only")
        (other / name).parent.mkdir(parents=True, exist_ok=True)
        self.commit(other, name, text)
        git(other, "push", "origin", "main")

    def origin_log(self):
        return subprocess.run(["git", "--git-dir", str(self.origin), "log", "--format=%s", "main"],
                              capture_output=True, text=True).stdout.split()


class TestMerge(MergeBase):
    def test_rebase_checks_push_and_local_main(self):
        self.commit(self.wt, "b.txt", "b\n")
        self.other_push("c.txt", "c\n")
        sha = core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.origin_log(), ["b.txt", "c.txt", "init"])
        self.assertEqual(core.load_run(self.paths, "x")["state"], "merged")
        local = subprocess.run(["git", "rev-parse", "main"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertTrue(local.startswith(sha[:10]))

    def test_lead_merges_from_its_copy(self):
        """A lead calls dispatch from its copy: HUB is the copy, main is checked out in the main checkout."""
        self.commit(self.wt, "b.txt", "b\n")
        self.paths.hub = self.wt
        sha = core.cmd_merge(self.sh, self.paths, "x")
        self.assertNotIn("not fast-forwarded", sha)
        local = subprocess.run(["git", "rev-parse", "main"], cwd=self.repo, capture_output=True, text=True).stdout
        self.assertTrue(local.startswith(sha[:10]))
        self.assertTrue((self.repo / "b.txt").is_file())  # main's working tree is fast-forwarded, not only the ref

    def test_cli_merge_defaults_to_uml_run(self):
        self.commit(self.wt, "b.txt", "b\n")
        exe = Path(__file__).resolve().parent / "dispatch"
        env = {"UML_STATE": str(self.paths.state), "UML_RUN": "x", "PATH": "/usr/bin:/bin",
               "HOME": self.tmp.name}
        p = subprocess.run([sys.executable, str(exe), "merge"], capture_output=True, text=True, env=env, cwd=self.wt)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("merged into main", p.stdout)
        self.assertEqual(self.origin_log(), ["b.txt", "init"])

    def test_conflict_refused_and_origin_untouched(self):
        self.commit(self.wt, "a.txt", "mine\n")
        self.other_push("a.txt", "theirs\n")
        with self.assertRaisesRegex(core.DispatchError, "conflict"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.origin_log(), ["a.txt", "init"])
        st = subprocess.run(["git", "status"], cwd=self.wt, capture_output=True, text=True).stdout
        self.assertNotIn("rebase in progress", st)

    def test_red_check_refused(self):
        (self.wt / "projects" / "demo-a" / "ok.txt").unlink()
        git(self.wt, "add", "-A")
        git(self.wt, "commit", "-m", "break")
        with self.assertRaisesRegex(core.DispatchError, "check `test -f ok.txt` failed"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.origin_log(), ["init"])

    def test_dirty_and_empty_refused(self):
        with self.assertRaisesRegex(core.DispatchError, "no new commits"):
            core.cmd_merge(self.sh, self.paths, "x")
        (self.wt / "a.txt").write_text("dirty\n")
        with self.assertRaisesRegex(core.DispatchError, "uncommitted"):
            core.cmd_merge(self.sh, self.paths, "x")

    def test_lock_is_a_queue(self):
        self.commit(self.wt, "b.txt", "b\n")
        with core.file_lock(self.paths.state / "merge.lock"):
            with self.assertRaisesRegex(core.DispatchError, "the lock is held"):
                core.cmd_merge(self.sh, self.paths, "x", lock_wait=0)
        core.cmd_merge(self.sh, self.paths, "x")


class TestCli(unittest.TestCase):
    def test_second_watcher_exits_quietly(self):
        import fcntl
        exe = Path(__file__).resolve().parent / "dispatch"
        with tempfile.TemporaryDirectory() as d:
            Path(d, "runs").mkdir()
            env = {"UML_STATE": d, "PATH": "/usr/bin:/bin", "ORCA_BIN": "/nonexistent"}
            with open(Path(d) / "watch.lock", "a+") as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                p = subprocess.run([sys.executable, str(exe), "watch", "--timeout", "5", "--interval", "1"],
                                   capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))

    def test_watch_hook_stdin(self):
        exe = Path(__file__).resolve().parent / "dispatch"
        with tempfile.TemporaryDirectory() as d:
            env = {"UML_STATE": d, "PATH": "/usr/bin:/bin", "ORCA_BIN": "/nonexistent"}
            Path(d, "dispatcher.json").write_text('{"session_id": "B"}')
            p = subprocess.run([sys.executable, str(exe), "watch", "--hook-stdin", "--timeout", "5", "--interval", "1"],
                               input='{"session_id": "C", "hook_event_name": "Stop"}', capture_output=True,
                               text=True, env=env, timeout=30)
            self.assertEqual((p.returncode, p.stdout, p.stderr), (0, "", ""))
            Path(d, "dispatcher.json").unlink()
            for said in ('{"session_id": "A"}', "{"):
                p = subprocess.run([sys.executable, str(exe), "watch", "--hook-stdin", "--timeout", "61", "--interval", "1"],
                                   input=said, capture_output=True, text=True, env=env, timeout=30)
                self.assertEqual((p.returncode, p.stderr), (0, ""))
            self.assertFalse(Path(d, "dispatcher.json").exists())
            Path(d, "dispatcher.json").write_text('{"session_id": "B"}')
            p = subprocess.run([sys.executable, str(exe), "watch", "--hook-stdin", "--timeout", "61", "--interval", "1"],
                               input='{', capture_output=True, text=True, env=env, timeout=30)
            self.assertEqual(p.returncode, 2)  # garbage on stdin — as without a session

    def test_merge_without_run(self):
        exe = Path(__file__).resolve().parent / "dispatch"
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run([sys.executable, str(exe), "merge"], capture_output=True, text=True,
                               env={"UML_STATE": d, "PATH": "/usr/bin:/bin"})
            self.assertEqual(p.returncode, 1)
            self.assertIn("name the run", p.stderr)

    def test_help_and_error_code(self):
        exe = Path(__file__).resolve().parent / "dispatch"
        with tempfile.TemporaryDirectory() as d:
            env = {"UML_STATE": d, "PATH": "/usr/bin:/bin"}
            p = subprocess.run([sys.executable, str(exe), "inbox"], capture_output=True, text=True, env=env)
            self.assertEqual((p.returncode, p.stdout.strip()), (0, "Nothing is waiting for you."))
            p = subprocess.run([sys.executable, str(exe), "answer", "5", "yes"], capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 1)
            self.assertIn("no question 5", p.stderr)


if __name__ == "__main__":
    unittest.main()
