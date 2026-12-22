"""The start: the scope is not wider than the card and the lead, workers of one lead do not overlap."""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import launch  # noqa: E402
import test_dispatch as td  # noqa: E402


class Start(td.Base):
    def setUp(self):
        super().setUp()
        for rel in ("projects/demo-b", "projects/demo-kit", "work/problems", "tools/x"):
            (self.hub / rel).mkdir(parents=True)
        (self.hub / "projects/demo-a/PROJECT.md").write_text(
            "---\nkind: web\nsparse_extra: [projects/demo-kit]\nsparse_read: [projects/demo-b]\n---\n")

    def refused(self, why, **kw):
        before = len(core.load_runs(self.paths))
        with self.assertRaisesRegex(core.DispatchError, why):
            self.start(**kw)
        self.assertEqual(len(core.load_runs(self.paths)), before)

    def as_agent(self, run, role="lead"):
        os.environ.update(UML_ROLE=role, UML_RUN=run["run_id"], UML_SCOPE=",".join(run["scope_paths"]))

    def worker(self, scope, **kw):
        return self.start(role="worker", scope=scope, done="the test is green", **kw)


class TestScope(Start):
    def test_not_wider_than_the_card(self):
        for scope in ("projects/demo-b", ".", "projects", "projects/demo-a, tools/x", "projects/demo-a2, projects/demo-a"):
            (self.hub / "projects/demo-a2").mkdir(exist_ok=True)
            self.refused("wider than the scope of project demo-a", scope=scope)
        for scope in ("projects/demo-a/src", "projects/demo-kit, projects/demo-a", "projects/demo-a, work/problems"):
            self.start(scope=scope)

    def test_hub_is_not_limited_and_dispatcher_may_widen(self):
        self.start(project="hub", scope="projects/demo-b, tools/x")
        self.start(project="hub")
        run = self.start(scope="projects/demo-b", outside="a shared scene")
        self.assertEqual(run["scope_outside"], "a shared scene")

    def test_agent_gives_no_more_than_it_has(self):
        self.as_agent(self.start(scope="projects/demo-a/src"))
        self.refused("wider than the scope of run", role="worker", scope="projects/demo-a/tools", done="x")
        self.refused("wider than the scope of run", project="hub")  # the hub is no way around the border
        self.assertEqual(self.worker("projects/demo-a/src/core")["parent"], os.environ["UML_RUN"])

    def test_widened_lead_passes_it_to_its_worker(self):
        self.as_agent(self.start(scope="projects/demo-b", outside="a shared scene"))
        self.assertEqual(self.worker("projects/demo-b/src")["scope_outside"], "a shared scene")


class TestWorkers(Start):
    def test_scope_and_done_are_required(self):
        self.refused("--scope and --done", role="worker")
        self.refused("--done", role="worker", scope="projects/demo-a/src", done=" ")
        self.refused("--scope", role="worker", done="test")

    def test_live_workers_of_one_lead_do_not_overlap(self):
        self.as_agent(self.start())
        first = self.worker("projects/demo-a/src/core, work/problems")
        for scope in ("projects/demo-a/src/core", "projects/demo-a/src/core/world.js", "projects/demo-a/src", "projects/demo-a/SRC/Core",
                      "projects/demo-a//src/core", "projects/demo-a/./src"):
            self.refused(f"overlaps.*{first['run_id']}", role="worker", scope=scope, done="x")
        self.worker("projects/demo-a/src/view, work/problems")
        self.worker("projects/demo-a/src/core2")

    def test_finished_worker_frees_its_place(self):
        self.as_agent(self.start())
        first = self.worker("projects/demo-a/src")
        self.write_status(first["run_id"], state="done")
        second = self.worker("projects/demo-a/src")
        core.cmd_stop(self.sh, self.paths, second["run_id"])
        self.worker("projects/demo-a/src")

    def test_other_lead_is_not_counted(self):
        a, b = self.start(), self.start()
        self.as_agent(a)
        self.worker("projects/demo-a/src")
        self.as_agent(b)
        self.worker("projects/demo-a/src")

    def test_overlap(self):
        self.assertEqual(launch.overlap(["."], ["projects/a"]), ["projects/a"])
        self.assertEqual(launch.overlap(["work/problems"], ["work/problems", "."]), [])
        self.assertEqual(launch.overlap(["projects/a"], ["projects/ab"]), [])


if __name__ == "__main__":
    unittest.main()
