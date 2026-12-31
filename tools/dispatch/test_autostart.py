"""The helper's job of launchd: when it is there, what is in it, when it goes. launchctl is a small script that remembers; the script of the job itself runs for real."""
import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import assist  # noqa: E402
import autostart  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import folder_access  # noqa: E402
import foreign  # noqa: E402
import installed  # noqa: E402
import joining  # noqa: E402

CTL = '''#!/bin/sh
at=$(dirname "$0")/..
echo "$1" >> "$at/ctl.log"
case $1 in
print) [ -f "$at/loaded" ] && echo "state = running" ;;
bootstrap) [ ! -f "$at/refuses" ] && touch "$at/loaded" ;;
bootout) rm -f "$at/loaded" ;;
esac
'''


@unittest.skipUnless(sys.platform == "darwin", "launchd is only on a Mac")
class TestJob(installed.Installed):
    def setUp(self):
        super().setUp()
        foreign.write(self.root, {"bin/launchctl": CTL, "bin/claude": "#!/bin/sh\n"})
        for name in ("launchctl", "claude"):
            (self.root / "bin" / name).chmod(0o755)
        os.environ.update(PATH=f"{self.root / 'bin'}:{os.environ['PATH']}", UML_LAUNCH_AGENTS=str(self.root / "agents"), UML_LINK=json.dumps(["cat"]))
        self.helper()
        self.file = autostart.file(self.paths.state)

    def helper(self) -> None:
        core.write_json(self.paths.state / "helper.json", {"name": "book", "to": ["me@main"], "key": "/none", "since": 1})

    def loaded(self) -> bool:
        return (self.root / "loaded").exists()

    def asked(self, what: str) -> int:
        log = self.root / "ctl.log"
        return log.read_text().split().count(what) if log.exists() else 0

    def script(self) -> subprocess.CompletedProcess:
        """What launchd runs."""
        job = plistlib.loads(self.file.read_bytes())
        return subprocess.run(job["ProgramArguments"], env={**os.environ, **job["EnvironmentVariables"]}, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    def test_it_is_set_once_and_a_chat_with_another_path_does_not_change_it(self):
        assist.ensure(self.paths)
        job = plistlib.loads(self.file.read_bytes())
        self.assertEqual((job["RunAtLoad"], job["KeepAlive"], job["ProcessType"], self.loaded()), (True, {"SuccessfulExit": False}, "Interactive", True))
        self.assertIn(str(self.root / "bin"), job["EnvironmentVariables"]["PATH"])
        before = self.file.read_bytes()
        with mock.patch.dict(os.environ, PATH=f"/opt/other:{os.environ['PATH']}"):
            assist.ensure(self.paths)
        self.assertEqual((self.file.read_bytes(), self.asked("bootstrap"), self.asked("bootout")), (before, 1, 0))

    def test_a_chat_with_another_python_does_not_cut_the_connection(self):
        foreign.write(self.root, {"py/python3": f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', "old/python3": "#!/bin/sh\nexit 1\n"})
        for name in ("py", "old"):
            (self.root / name / "python3").chmod(0o755)
        assist.ensure(self.paths)
        job = plistlib.loads(self.file.read_bytes())
        job["ProgramArguments"][4] = str(self.root / "py/python3")
        self.file.write_bytes(before := plistlib.dumps(job))
        assist.ensure(self.paths)
        self.assertEqual((self.file.read_bytes(), self.asked("bootout")), (before, 0))
        job["ProgramArguments"][4] = str(self.root / "old/python3")  # too old for the tool
        self.file.write_bytes(plistlib.dumps(job))
        assist.ensure(self.paths)
        self.assertNotIn(str(self.root / "old/python3"), plistlib.loads(self.file.read_bytes())["ProgramArguments"])

    def copy(self) -> Path:
        """An agent's copy of the workshop: `stop` removes it."""
        at = self.root / "copy"
        engine.git(self.engine, "worktree", "add", "-q", "--detach", str(at))
        return at

    def test_an_agent_that_looks_from_its_copy_does_not_tie_the_job_to_it(self):
        """31.12: an agent ran `dispatch machines`, the job led into its copy from then on; `stop` removed the copy and the helper was gone for nine hours."""
        assist.ensure(core.Paths(state=self.paths.state, hub=self.copy()))
        self.assertEqual(os.path.realpath(plistlib.loads(self.file.read_bytes())["ProgramArguments"][5]), os.path.realpath(self.engine))
        assist.ensure(self.paths)
        self.assertEqual(self.asked("bootout"), 0, "the same job from both: the connection is not cut")

    def test_its_code_is_removed_under_it_and_it_goes_on_from_the_main_copy(self):
        at = self.copy()
        autostart.ensure(self.paths, mine=True)
        now = self.paths.state / "assist/now.json"
        p = subprocess.Popen([sys.executable, "-B", str(at / "tools/dispatch/assist.py"), "serve", str(self.paths.state)], cwd="/", env={**os.environ, autostart.KEPT: "1"},
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def end() -> None:
            """What it has started (a sweep, a look at the plugins) still writes into the state: the folder is removed only after them."""
            p.kill()
            p.wait()
            late = time.monotonic() + 20
            while subprocess.run(["pgrep", "-f", str(self.paths.state)], capture_output=True).returncode == 0 and time.monotonic() < late:
                time.sleep(0.1)
        self.addCleanup(end)

        def until(what) -> bool:
            end = time.monotonic() + 30
            while not (done := what()) and p.poll() is None and time.monotonic() < end:
                time.sleep(0.1)
            return bool(done)
        self.assertTrue(until(lambda: (core.read_json(now, None) or {}).get("heard")))
        shutil.rmtree(at)
        self.assertTrue(until(lambda: str(at) not in subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(p.pid)], capture_output=True, text=True).stdout), "still the removed code")
        self.assertIsNone(p.poll(), "it has left")
        gone = time.time()
        self.assertTrue(until(lambda: (core.read_json(now, None) or {}).get("heard", 0) > gone), "it does not call any more")
        self.assertTrue(self.file.is_file())

    def test_why_it_left_is_written_down(self):
        assist.ensure(self.paths)
        (self.paths.state / "off").touch()
        self.assertEqual(self.script().returncode, 0)
        self.assertEqual(core.read_json(self.paths.state / "assist/left.json", {}).get("why"), "off")

    def test_it_does_not_cut_itself_off(self):
        autostart.ensure(self.paths, mine=True)
        self.assertEqual((self.file.is_file(), self.asked("bootstrap"), self.asked("bootout")), (True, 0, 0))

    def test_launchd_refuses_and_the_process_starts_as_before(self):
        (self.root / "refuses").touch()
        with mock.patch.object(assist, "subprocess") as begun, mock.patch.object(autostart, "time"):
            assist.ensure(self.paths)
        self.assertEqual((begun.Popen.call_count, self.file.exists()), (1, False))

    def test_off_and_leave_take_it_away(self):
        for end in (lambda: self.assertEqual(self.dispatch("off").returncode, 0), lambda: joining.leave(self.paths)):
            (self.paths.state / "off").unlink(missing_ok=True)
            self.helper()
            assist.ensure(self.paths)
            self.assertTrue(self.file.is_file() and self.loaded())
            end()
            self.assertFalse(self.file.exists() or self.loaded())
            assist.ensure(self.paths)
            self.assertFalse(self.file.exists() or self.loaded(), "and it does not come back by itself")

    def test_the_state_folder_is_gone_and_so_is_the_job(self):
        assist.ensure(self.paths)
        (self.paths.state / "helper.json").unlink()
        self.assertEqual(self.script().returncode, 0)
        self.assertFalse(self.file.exists() or self.loaded())

    def test_an_update_that_broke_off_is_finished_before_the_code_runs(self):
        assist.ensure(self.paths)
        new = self.version("0.2.0", {"core/tools/dispatch/errands.py": (HERE / "errands.py").read_text() + "# newer\n"})
        put, count = engine.put, []

        def breaks(path, *a, **k):
            if path.is_relative_to(self.engine):
                count.append(path)
                if len(count) == 30:
                    raise KeyboardInterrupt  # killed in the middle
            return put(path, *a, **k)
        with mock.patch.object(engine, "put", breaks), self.assertRaises(KeyboardInterrupt):
            engine.sync(self.engine, new, "0.2.0")
        self.assertTrue((self.paths.state / engine.UNFINISHED).is_file())
        engine.put(self.engine / "tools/dispatch/assist.py", b"import half_of_it\n")  # the worst: what is there now cannot even start
        (self.paths.state / "off").touch()  # the process looks and leaves
        self.assertEqual(self.script().returncode, 0, (self.paths.state / "assist/errors.log").read_text())
        self.assertEqual(engine.info(self.engine)["version"], "0.2.0")
        self.assertTrue((self.engine / "tools/dispatch/errands.py").read_text().endswith("# newer\n"))
        self.assertFalse((self.paths.state / engine.UNFINISHED).exists())
        self.assertEqual(engine.git(self.engine, "status", "--porcelain"), "")


class TestAccess(unittest.TestCase):
    def test_a_folder_macos_has_not_opened_yet_is_named_and_asked_again(self):
        look, now = mock.Mock(poll=mock.Mock(return_value=None)), [0.0]
        access = folder_access.Access(None, True, popen=lambda *a, **k: look, clock=lambda: now[0])
        self.assertIn("presses Allow", access.why("/there"))
        look.poll.return_value = 13
        self.assertIn("Privacy & Security", access.why("/there"))
        now[0] += folder_access.AGAIN + 1
        look.poll.return_value = 0
        self.assertEqual(access.why("/there"), "")
        self.assertEqual(folder_access.Access(None, False, popen=None).why("/there"), "", "a process from a chat has its rights already")


if __name__ == "__main__":
    unittest.main()
