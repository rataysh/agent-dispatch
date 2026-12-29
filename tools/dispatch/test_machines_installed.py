"""A helper with the plugin installed: any chat opened there keeps the connection alive and brings a new version; no chat there becomes the dispatcher."""
import json
import os
import signal
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import assist  # noqa: E402
import dispatch_core as core  # noqa: E402
import engine  # noqa: E402
import installed  # noqa: E402
import workshop  # noqa: E402


class TestInstalled(installed.Installed):
    def setUp(self):
        super().setUp()
        os.environ["UML_LINK"] = json.dumps(["cat"])  # its own word comes back: an answer without orders
        core.write_json(self.paths.state / "helper.json", {"name": "book", "to": ["me@main"], "key": "/none", "since": 1})
        self.addCleanup(self.end)

    def now(self) -> dict:
        return core.read_json(self.paths.state / "assist/now.json", None) or {}

    def end(self):
        (self.paths.state / "helper.json").unlink(missing_ok=True)  # it leaves by itself
        self.until(lambda: not assist.running(self.paths.state), "it has not left")

    def until(self, true, why):
        end = time.monotonic() + 30
        while not true():
            if time.monotonic() > end:
                os.kill(self.now().get("pid") or os.getpid(), signal.SIGTERM)
                self.fail(why)
            time.sleep(0.1)

    def chat(self, event: str, **said):
        hook = self.source.parent / "hooks/hook.sh"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text((HERE.parent / "plugin/parts/hooks/hook.sh.in").read_text())
        return self.call("sh", hook, event, stdin={"session_id": "S", "cwd": "/", **said})

    def test_a_chat_starts_the_connection_and_an_update_does_not_break_it(self):
        self.chat("start")
        self.until(lambda: self.now().get("heard"), "the connection has not begun")
        self.source = self.version("0.2.0", {"core/tools/dispatch/errands.py": (HERE / "errands.py").read_text() + "# newer\n"})
        self.chat("start")
        self.assertEqual(engine.info(self.engine)["version"], "0.2.0")
        at = time.time()
        self.until(lambda: self.now()["heard"] > at + 4, "it has not gone on after the update")

    def test_the_switch_ends_and_begins_the_connection(self):
        self.chat("start")
        self.until(lambda: self.now().get("heard"), "the connection has not begun")
        tool = self.engine / "tools/dispatch/dispatch"
        self.assertEqual(self.call(sys.executable, "-B", tool, "off").returncode, 0)
        self.until(lambda: not assist.running(self.paths.state), "switched off, it goes on")
        at = time.time()
        self.assertEqual(self.call(sys.executable, "-B", tool, "on").returncode, 0)
        self.until(lambda: self.now()["heard"] > at, "switched on, it has not begun")

    def test_an_appointment_is_refused_with_the_way_out(self):
        said = self.chat("prompt", prompt=f"/{workshop.BASE}:dispatch").stdout
        self.assertIn("NOT the dispatcher", said)
        self.assertIn("machines leave", said)
        self.assertFalse(self.paths.dispatcher.exists())


if __name__ == "__main__":
    unittest.main()
