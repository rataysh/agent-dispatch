"""Two computers whose users have different names: the shared table says `~/…`, and every path of a run is of the computer it is on."""
import json
import os
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import foreign  # noqa: E402
import test_dispatch as td  # noqa: E402
import two  # noqa: E402


class TestDifferentHomes(two.Two):
    def setUp(self):
        super().setUp()
        self.main_home, self.book_home = self.root / "Users/new-name", self.root / "Users/old-name"
        data = self.table()
        for name, row in data["repos"].items():
            row["clone"] = f"~/code/{name}"
        for home, hub in ((self.main_home, self.hub), (self.book_home, self.hub2)):
            for name in data["repos"]:
                td.git(self.root, "clone", "-q", str(self.root / f"{name}.git"), str(home / "code" / name))
            foreign.write(home, {".claude.json": json.dumps({"projects": {str(home / "code" / name): {"hasTrustDialogAccepted": True} for name in data["repos"]}})})
            self.push(hub, "the same table for both", {"repos.json": json.dumps(data)})
        for name in ("UML_WORKTREES", "CLAUDE_CONFIG_DIR"):  # both would name one folder for the two computers
            os.environ.pop(name)

    def env(self, far: bool = False, **more) -> dict:
        env = super().env(far, **more)
        link = json.loads(env["UML_LINK"])
        return {**env, "HOME": str(self.book_home if far else self.main_home), "UML_LINK": json.dumps([link[0], f"HOME={self.main_home}", *link[1:]])}  # ssh gives the main computer's home

    def test_from_the_start_to_the_merge(self):
        self.connect()
        rid = self.begin("--on", "book")["run_id"]
        far = core.load_run(self.far, rid)
        self.assertTrue(far["repo_copy"].startswith(f"{self.book_home}/"), far["repo_copy"])
        self.assertEqual(far["repo"]["clone"], str(self.book_home / "code/toys"))
        here = core.load_run(self.paths, rid)
        self.assertEqual([here[k].startswith(str(self.paths.state)) for k in ("status_file", "brief")], [True, True])
        self.commit(far, {"game/storm.js": "1\n"}, "storm")
        self.status(far, state="done")
        self.until(lambda: "state: done" in (self.paths.status / f"{rid}.md").read_text() if (self.paths.status / f"{rid}.md").is_file() else False, "the status has not come")
        self.assertIn("merged into main", self.dispatch("merge", rid))
        self.assertTrue((self.main_home / "code/toys/game/storm.js").is_file(), "the person's folder on the main computer is brought up to date")
        self.dispatch("stop", rid)
        self.assertEqual(core.load_run(self.paths, rid)["state"], "stopped")
        self.assertFalse((self.main_home / "agent-copies").exists() or (self.main_home / "Users").exists(), "nothing of the helper's folders appears here")


if __name__ == "__main__":
    unittest.main()
