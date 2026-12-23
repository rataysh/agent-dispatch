"""Who writes consents: only the dispatcher; names of runs and projects are not paths; the state folder is private."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402


class TestAgentsCannotApprove(td.Base):
    def test_agent_without_its_role(self):
        """`env -u UML_ROLE dispatch approve …`: the other variables of the run give the agent away."""
        for left in ("UML_RUN", "UML_STATUS", "UML_BRIEF"):
            with self.subTest(left=left), mock.patch.dict(os.environ, {left: "x"}), self.assertRaisesRegex(core.DispatchError, "the dispatcher does this"):
                os.environ.pop("UML_ROLE", None)
                core.require_dispatcher("approve", {}, self.paths)

    def test_only_the_named_chat_writes_consents(self):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("UML_", "CLAUDE"))}
        with mock.patch.dict(os.environ, clean, clear=True):
            core.require_dispatcher("approve", {}, self.paths)  # a person in their own terminal
            os.environ["CLAUDE_CODE_SESSION_ID"] = "A"
            for named in (None, "B"):
                if named:
                    core.write_dispatcher(self.paths, named)
                with self.assertRaisesRegex(core.DispatchError, "only the dispatcher's chat"):
                    core.require_dispatcher("approve", {}, self.paths)
            core.require_dispatcher("status", {}, self.paths)
            core.require_dispatcher("merge", {}, self.paths)
            core.write_dispatcher(self.paths, "A")
            core.require_dispatcher("approve", {}, self.paths)

    def test_names_are_not_paths(self):
        for bad in ("../dispatcher", "..", ".", "a/b", "", "-x"):
            with self.subTest(bad=bad):
                for call in (core.load_run, lambda p, r: core.edit_run(p, r).__enter__()):
                    with self.assertRaisesRegex(core.DispatchError, "run name"):
                        call(self.paths, bad)
                with self.assertRaisesRegex(core.DispatchError, "project name"):
                    core.cmd_start(self.sh, self.paths, bad, "t", str(self.task))

    def test_state_is_private(self):
        was = os.umask(0o022)
        self.addCleanup(os.umask, was)
        paths = core.Paths(Path(self.tmp.name) / "deep/state", self.hub)
        core.write_dispatcher(paths, "A")
        self.assertEqual(paths.state.stat().st_mode & 0o777, 0o700)
        paths.state.chmod(0o755)
        paths.ensure()
        self.assertEqual(paths.state.stat().st_mode & 0o777, 0o700)
        for mode in (0o755, 0o700):
            ours = Path(self.tmp.name) / f"ours-{mode:o}"
            ours.mkdir()
            ours.chmod(mode)
            self.assertEqual(core.workshop.private(ours).stat().st_mode & 0o777, 0o700, "our own folder is closed, not refused")
        shared = Path(self.tmp.name) / "shared"
        shared.mkdir(mode=0o755)
        (Path(self.tmp.name) / "link").symlink_to(shared)
        for folder in (Path(self.tmp.name) / "link", Path("/usr")):  # behind a link; not ours
            with self.assertRaisesRegex(core.workshop.Broken, "open to other users"):
                core.workshop.private(folder)
        self.assertEqual(shared.stat().st_mode & 0o777, 0o755, "someone else's folder behind a link is left alone")
        shared.chmod(0o700)
        core.workshop.private(Path(self.tmp.name) / "link")

    def test_agent_role(self):
        for cmd, args in (("answer", {}), ("approve", {}), ("merge", {"approved": "go"}),
                          ("merge", {"no_checks": True}), ("merge", {"outside": "x"}), ("start", {"outside": "x"})):
            with self.subTest(cmd=cmd, args=args):
                why = "the dispatcher decides, with a reason; the owner's word is not needed" if args == {"outside": "x"} else "the dispatcher does this"
                with mock.patch.dict(os.environ, {"UML_ROLE": "lead"}), self.assertRaisesRegex(core.DispatchError, why):
                    core.require_dispatcher(cmd, args)
                with mock.patch.dict(os.environ):
                    os.environ.pop("UML_ROLE", None)
                    core.require_dispatcher(cmd, args)
        with mock.patch.dict(os.environ, {"UML_ROLE": "lead"}):
            core.require_dispatcher("merge", {"approved": None, "no_checks": False})

    def test_cli(self):
        run = self.start()
        exe = Path(__file__).resolve().parent / "dispatch"
        env = {"UML_STATE": str(self.paths.state), "PATH": "/usr/bin:/bin", "HOME": self.tmp.name}
        argv = [sys.executable, str(exe), "approve", run["run_id"], "merge", "merge it"]
        self.assertEqual(self.sh.run(["env", "-i", *(f"{k}={v}" for k, v in env.items()), "UML_ROLE=lead", *argv])[0], 1)
        self.assertEqual(self.sh.run(["env", "-i", *(f"{k}={v}" for k, v in env.items()), *argv])[0], 0)
        saved = json.loads((self.paths.runs / f"{run['run_id']}.json").read_text())
        self.assertEqual([(a["kind"], a["words"]) for a in saved["approvals"]], [("merge", "merge it")])


if __name__ == "__main__":
    unittest.main()
