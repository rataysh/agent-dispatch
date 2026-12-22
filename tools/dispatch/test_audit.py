"""The whole way of a run: a conditional "go", the owner's refusal, a fresh base, racing writers, the CLI; the watcher's events are in test_wakeups.py. State is temporary, the terminals are fake, git is real."""
import json
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import policy  # noqa: E402
import test_dispatch as td  # noqa: E402

CONDITIONAL = "play it on the phone first, smooth — go"


class TestConditionalGo(unittest.TestCase):
    def kinds(self, go, text="go", what="merge the demo into main"):
        return policy.approve_from_answer({}, {"kind": "decide", "what": what, "go": go}, text)

    def test_go_on_a_condition_is_not_a_consent(self):
        for go in (CONDITIONAL, "after the check, merge", "merge if it is smooth on the phone", "When you have checked it — merge",
                   "play levels 1–2 and, if smooth, \"go\"", "merge as soon as the measurement passes", "merge tomorrow", "play it on the phone — merge"):
            with self.subTest(go=go):
                self.assertEqual(self.kinds(go), [])
        for word in ("if", "when"):
            self.assertEqual(self.kinds("merge", what=f"merge the demo {word} it is smooth on the phone"), [])
        self.assertEqual(self.kinds("merge", "go, check it on the phone first"), [])

    def test_plain_recommendation_still_works(self):
        for go in ("merge", "go — tests are green, 60 fps on the benchmark", "yes", ""):
            with self.subTest(go=go):
                self.assertEqual(self.kinds(go), ["merge"])

    def test_explicit_words_win_and_cover_only_what_they_name(self):
        self.assertEqual(self.kinds(CONDITIONAL, "go, merge"), ["merge"])
        self.assertEqual(self.kinds(CONDITIONAL, "yes, merge it"), ["merge"])
        self.assertEqual(self.kinds(CONDITIONAL, "go, merge", "merge and publish to the site"), ["merge"])
        self.assertEqual(self.kinds(CONDITIONAL, "publish", "merge and publish to the site"), ["publish"])
        self.assertEqual(self.kinds(CONDITIONAL, "go, don't merge"), [])
        self.assertEqual(self.kinds(CONDITIONAL, "go, merge after the check"), [])


class TestAnswerSaysNoConsent(td.MergeBase):
    def setUp(self):
        super().setUp()
        core.cmd_show_first(self.paths, "x", "show me first")
        self.commit(self.wt, "b.txt", "b\n")
        self.write_status("x", needs_owner=f"merge the demo · merge or changes · {CONDITIONAL}")
        core.cmd_inbox(self.paths)

    def sent(self):
        c = self.sh.term_calls(["terminal", "send"])[-1]
        return c[c.index("--text") + 1]

    def test_go_is_delivered_without_consent_and_merge_waits(self):
        it = core.cmd_answer(self.sh, self.paths, 1, "go")
        self.assertIn("no consent", it["no_consent"])
        self.assertIn("approve x merge", it["no_consent"])
        self.assertIn("this is no consent to merge", self.sent())
        with self.assertRaisesRegex(core.DispatchError, "asked to see it first"):
            core.cmd_merge(self.sh, self.paths, "x")

    def test_explicit_go_opens_merge(self):
        it = core.cmd_answer(self.sh, self.paths, 1, "go, merge")
        self.assertIsNone(it["no_consent"])
        core.cmd_merge(self.sh, self.paths, "x")
        self.assertIn("b.txt", self.origin_log())

    def test_same_question_after_the_condition_gets_a_new_number(self):
        core.cmd_answer(self.sh, self.paths, 1, "go")
        self.write_status("x", needs_owner="none")
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you."])
        self.write_status("x", needs_owner=f"merge the demo · merge or changes · {CONDITIONAL}")
        self.assertIn("**2** · decide", core.cmd_inbox(self.paths)[1])


class TestRejected(td.MergeBase):
    WORDS = "the quality is too low"

    def setUp(self):
        super().setUp()
        self.commit(self.wt, "b.txt", "b\n")
        self.write_status("x", state="done", needs_owner="merge the demo · merge or changes · merge")
        core.cmd_inbox(self.paths)
        self.sh.terminals = [{"handle": "own_1", "worktreePath": str(self.wt)}]

    def recover(self):
        return "\n".join(core.cmd_recover(self.sh, self.paths))

    def test_rejected_run_is_finished_and_never_merged(self):
        core.cmd_reject(self.paths, "x", self.WORDS)
        run = core.load_run(self.paths, "x")
        self.assertEqual((run["state"], run["rejected"]["words"]), ("rejected", self.WORDS))
        self.assertIn("rejected", core.FINISHED_RUN_STATES)
        self.assertEqual(core.cmd_inbox(self.paths), ["Nothing is waiting for you."])
        self.assertNotIn("dispatch merge", self.recover())
        with self.assertRaisesRegex(core.DispatchError, f"owner rejected.*{self.WORDS}"):
            core.cmd_merge(self.sh, self.paths, "x")
        core.cmd_stop(self.sh, self.paths, "x")  # a closed terminal does not lift the refusal
        with self.assertRaisesRegex(core.DispatchError, "owner rejected"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.origin_log(), ["init"])

    def test_owner_may_change_their_mind(self):
        core.cmd_reject(self.paths, "x", self.WORDS)
        core.cmd_merge(self.sh, self.paths, "x", approved="all right, merge it")
        self.assertIn("b.txt", self.origin_log())
        self.assertNotIn("rejected", core.load_run(self.paths, "x"))

    def test_rejected_while_checks_run(self):
        real = self.sh.run

        def run(argv, **kw):
            if argv[:2] == ["/bin/sh", "-c"] and argv[2] == "test -f ok.txt":
                core.cmd_reject(self.paths, "x", self.WORDS)
            return real(argv, **kw)

        with mock.patch.object(self.sh, "run", run), self.assertRaisesRegex(core.DispatchError, "owner rejected"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.assertEqual(self.origin_log(), ["init"])

    def test_merged_run_cannot_be_rejected(self):
        core.cmd_merge(self.sh, self.paths, "x")
        with self.assertRaisesRegex(core.DispatchError, "already in main"):
            core.cmd_reject(self.paths, "x", self.WORDS)
        core.cmd_approve(self.paths, "x", "publish", "to the site")
        with self.assertRaisesRegex(core.DispatchError, "consent to publish is taken back"):
            core.cmd_reject(self.paths, "x", self.WORDS)
        self.assertEqual(core.load_run(self.paths, "x")["approvals"], [])

    def test_agent_cannot_reject(self):
        with mock.patch.dict("os.environ", {"UML_ROLE": "lead"}), self.assertRaises(core.DispatchError):
            core.require_dispatcher("reject", {})

    def test_recover_does_not_push_what_waits_or_has_nothing(self):
        self.assertNotIn("dispatch merge", self.recover())  # an open question about merging
        self.assertIn("waits for the owner's answer", self.recover())
        self.write_status("x", state="done", nothing_to_ship="only a review")
        self.assertIn("All in order", self.recover())
        with self.assertRaisesRegex(core.DispatchError, "nothing to merge.*only a review"):
            core.cmd_merge(self.sh, self.paths, "x")
        self.write_status("x", state="done")
        self.assertIn("`dispatch merge x`", self.recover())


class TestStaleBase(td.MergeBase):
    """The main copy (workspace: main); the sparse one is in tools/worktree/test_worktree.py, the function is the same."""

    def setUp(self):
        super().setUp()
        import main_copy
        self.main_copy = main_copy
        git = self.git = lambda *a: self.sh.git(self.repo, *a)
        git("checkout", "-b", "old")
        self.commit(self.repo, "old.txt", "old\n")
        git("checkout", "main")
        self.other_push("stacks.txt", "rules\n")

    def test_main_is_pulled_into_the_run(self):
        self.main_copy.take(self.sh, self.repo, "r1", "old")
        self.assertTrue((self.repo / "stacks.txt").is_file())
        self.assertTrue((self.repo / "old.txt").is_file())
        self.git("checkout", "main")
        self.main_copy.take(self.sh, self.repo, "r2")  # the local main is behind
        self.assertTrue((self.repo / "stacks.txt").is_file())

    def test_conflict_or_no_connection_is_a_refusal(self):
        self.git("checkout", "old")
        self.commit(self.repo, "stacks.txt", "other\n")
        self.git("checkout", "main")
        with self.assertRaisesRegex(self.main_copy.Busy, "(?s)old.*stacks.txt"):
            self.main_copy.take(self.sh, self.repo, "r1", "old")
        self.git("remote", "set-url", "origin", "/nonexistent")
        with self.assertRaisesRegex(self.main_copy.Busy, "origin/main"):
            self.main_copy.take(self.sh, self.repo, "r1")
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "HEAD")[1].strip(), "main")


class TestRunFileRace(td.Base):
    def test_parallel_writers_keep_both(self):
        rid = self.start()["run_id"]
        real = core.write_json

        def slow(path, data):
            if path.parent == self.paths.runs:
                time.sleep(0.3)
            real(path, data)

        with mock.patch.object(core, "write_json", slow):
            threads = [threading.Thread(target=core.cmd_approve, args=(self.paths, rid, kind, "to the site")) for kind in ("merge", "publish")]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual({a["kind"] for a in core.load_run(self.paths, rid)["approvals"]}, {"merge", "publish"})


class TestMergeRace(td.MergeBase):
    def test_consent_given_while_merge_writes_is_kept(self):
        self.commit(self.wt, "b.txt", "b\n")
        real, threads = core.write_json, []

        def slow(path, data):
            if path.parent == self.paths.runs and data.get("state") == "merged" and not threads:
                threads.append(threading.Thread(target=core.cmd_approve, args=(self.paths, "x", "publish", "publish to the site")))
                threads[0].start()
                time.sleep(0.3)
            real(path, data)

        with mock.patch.object(core, "write_json", slow):
            core.cmd_merge(self.sh, self.paths, "x")
            threads[0].join()
        run = core.load_run(self.paths, "x")
        self.assertEqual((run["state"], [a["kind"] for a in run["approvals"]]), ("merged", ["publish"]))


class TestWholeWay(td.MergeBase):
    """Start → question → answer → merge → refusal → recovery: CLI commands, real copies and git, fake terminals."""

    def setUp(self):
        super().setUp()
        import shutil
        for rel in ("tools/dispatch", "tools/worktree", "tools/worktree-gc", "tools/stack", "work/_template"):
            shutil.copytree(td.REPO / rel, self.repo / rel, dirs_exist_ok=True, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        hook = self.repo / "tools/agent-hooks/resources.py"
        hook.parent.mkdir(parents=True)
        hook.write_text("")
        (self.repo / "projects/demo-a/PROJECT.md").write_text("---\nkind: web\nchecks: test -f ok.txt\n---\n")
        td.git(self.repo, "add", "-A")
        td.git(self.repo, "commit", "-m", "hub")
        td.git(self.repo, "push", "origin", "main")
        (self.paths.runs / "x.json").unlink()
        root = Path(self.tmp.name)
        self.program = root / "agent-term"
        self.terms = root / "terms.json"
        self.terms.write_text("[]")
        self.program.write_text(f"""#!{sys.executable}
import json, sys
p, a = {str(self.terms)!r}, sys.argv[1:]
t = json.load(open(p))
if a[:2] == ["terminal", "create"]:
    n = len(t) + 1
    t.append({{"handle": f"own_{{n}}", "paneKey": f"p{{n}}"}})
    json.dump(t, open(p, "w"))
    r = {{"terminal": t[-1]}}
elif a[:2] == ["terminal", "list"]:
    r = {{"terminals": t}}
elif a[:2] == ["agent", "list"]:
    r = {{"agents": [{{"paneKey": x["paneKey"], "kind": "terminal", "state": "done"}} for x in t]}}
else:
    r = {{}}
print(json.dumps({{"ok": True, "result": r}}))
""")
        self.program.chmod(0o755)

    def cli(self, *args, code=0):
        env = {"UML_STATE": str(self.paths.state), "AGENT_TERM_BIN": str(self.program), "PATH": "/usr/bin:/bin", "HOME": self.tmp.name,
               "UML_WORKTREES": str(Path(self.tmp.name) / "copies")}
        p = subprocess.run([sys.executable, "-B", str(self.repo / "tools/dispatch/dispatch"), *args], cwd=self.repo,
                           capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def lead(self, title):
        rid = self.cli("start", "--project", "demo-a", "--title", title, "--task-file", str(self.task)).split()[1]
        wt = Path(core.load_run(self.paths, rid)["worktree"])
        self.commit(wt, f"projects/demo-a/{title}.txt", "work\n")
        return rid

    def test_whole_way(self):
        a = self.lead("good")
        self.cli("show-first", a, "show", "me", "first")
        self.write_status(a, state="done", needs_owner=f"merge good · merge or changes · {CONDITIONAL}")
        self.assertIn("**1** · decide", self.cli("inbox"))
        self.assertIn("no consent", self.cli("answer", "1", "go"))
        self.assertIn("asked to see it first", self.cli("merge", a, code=1))
        self.write_status(a, state="done", needs_owner="merge good, tested on the phone · merge or changes · merge")
        self.cli("inbox")
        self.assertNotIn("no consent", self.cli("answer", "2", "go"))
        self.assertIn("merged into main", self.cli("merge", a))

        b = self.lead("bad")
        self.write_status(b, state="done", needs_owner="merge bad · merge or changes · merge")
        self.assertIn("**3** · decide", self.cli("inbox"))
        self.assertIn("rejected", self.cli("reject", b, "it looks bad"))
        self.assertIn("owner rejected", self.cli("merge", b, code=1))
        self.assertIn("All in order", self.cli("recover"))
        c = self.lead("lost")
        self.terms.write_text(json.dumps(json.loads(self.terms.read_text())[:2]))
        out = self.cli("recover")
        self.assertIn(c, out)
        self.assertNotIn(f"{b} ", out)
        self.assertEqual(self.origin_log()[0], "projects/demo-a/good.txt")


if __name__ == "__main__":
    unittest.main()
