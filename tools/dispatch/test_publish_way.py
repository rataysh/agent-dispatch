"""The whole way of publishing: a question or the owner's words → the dispatcher's CLI → the lead's command passes the hook publish-guard.

The command is not run: the hook gets its text as from Claude Code and says whether to let it through.
"""
import json
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_audit  # noqa: E402
import test_dispatch as td  # noqa: E402

UPLOAD = "python3 tools/store-upload/store_upload.py --aab a.aab"
COMMANDS = {"site": "cd ../demo-site && npm run site", "feed-draft": "python3 tools/outbox/outbox.py draft 12",
            "store-internal": "python3 tools/build/release.py --project . --store --aab --to-store --notes x",
            "store-alpha": UPLOAD + " --track alpha", "store-production": UPLOAD + " --track production"}


class TestPublishWay(test_audit.TestWholeWay):
    test_whole_way = None  # its own way of merging is tested there

    def opened(self, rid):
        """Which commands the hook lets this lead run."""
        run = core.load_run(self.paths, rid)
        env = {"PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": self.tmp.name, "UML_STATE": str(self.paths.state),
               "UML_ROLE": "lead", "UML_RUN": rid, "UML_PROJECT": "demo-a", "UML_HUB": run["worktree"]}

        def ask(cmd):
            data = {"tool_name": "Bash", "cwd": run["worktree"] + "/projects/demo-a", "tool_input": {"command": cmd}}
            return subprocess.run([sys.executable, "-B", str(td.REPO / ".claude/hooks/publish-guard.py")], input=json.dumps(data),
                                  capture_output=True, text=True, env=env)

        with ThreadPoolExecutor(4) as pool:  # each call is a process of its own and only reads
            said = dict(zip(COMMANDS, pool.map(ask, COMMANDS.values())))
        for p in said.values():
            self.assertEqual((p.returncode, p.stderr), (0, ""))
        return [way for way, p in said.items() if not p.stdout.strip()]

    def test_question_go_command(self):
        rid = self.lead("a")
        for n, (ask, way) in enumerate((("publish the game to the site · yes or later · publish", "site"),
                                        ("send video 12 to the feed as a draft · yes or no · send", "feed-draft"),
                                        ("release 1.2 to Demo Store · internal test or closed · to the closed test", "store-alpha"),
                                        ("release 1.2 to production in Demo Store · yes or no · release", "store-production")), 1):
            with self.subTest(ask=ask):
                with core.edit_run(self.paths, rid) as run:
                    run["approvals"] = []
                self.write_status(rid, needs_owner=ask)
                self.cli("inbox")
                self.assertEqual(self.opened(rid), [])
                self.assertNotIn("no consent", self.cli("answer", str(n), "go"))
                self.assertEqual(self.opened(rid), [way])

    def test_words_approve_command(self):
        rid = self.lead("a")
        for words, way in (("publish to the site", "site"), ("send it to my inbox", "feed-draft"),
                           ("release to internal testing", "store-internal"), ("to the closed test, not to production", "store-alpha")):
            with self.subTest(words=words):
                self.assertIn(f"→ {way}", self.cli("approve", rid, "publish", words))
                self.assertIn(way, self.opened(rid))
        self.assertNotIn("store-production", self.opened(rid))
        self.cli("reject", rid, "I changed my mind")
        self.assertEqual(self.opened(rid), [])

    def test_prod_of_a_web_game_opens_the_site(self):
        rid = self.lead("a")
        self.assertIn("→ site", self.cli("approve", rid, "publish", "You can merge them and push to prod.", "--to", "site"))
        self.assertEqual(self.opened(rid), ["site"])
        with core.edit_run(self.paths, rid) as run:
            run["approvals"] = []
        self.write_status(rid, needs_owner="publish the game to prod · yes or later · publish")
        self.cli("inbox")
        self.cli("answer", "1", "go")
        self.assertEqual(self.opened(rid), ["site"])

    def test_unclear_words_get_one_command(self):
        rid = self.lead("a")
        self.write_status(rid, needs_owner="release 1.2 to Demo Store · yes or no · release")
        self.cli("inbox")
        out = self.cli("answer", "1", "go")
        self.assertIn("it is not clear where to publish", out)
        self.assertIn(f'dispatch approve {rid} publish "<their words>" --to <place>', out)
        self.assertIn("is not recorded", self.cli("approve", rid, "publish", "go", code=1))
        self.assertIn("a refusal, a delay", self.cli("approve", rid, "publish", "not to production", "--to", "store-production", code=1))
        self.assertIn("unknown place", self.cli("approve", rid, "publish", "go", "--to", "prod", code=1))
        self.assertEqual(self.opened(rid), [])
        self.assertIn("→ store-alpha", self.cli("approve", rid, "publish", "go", "--to", "store-alpha"))
        self.assertEqual(self.opened(rid), ["store-alpha"])


if __name__ == "__main__":
    unittest.main()
