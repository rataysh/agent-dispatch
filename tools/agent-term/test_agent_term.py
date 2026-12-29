"""agent-term end to end: the real binary, real pseudoterminals, stub programs instead of an agent."""
import fcntl
import json
import os
import pty
import shlex
import shutil
import signal
import stat
import struct
import subprocess
import tempfile
import termios
import time
import unittest
from pathlib import Path
from unittest import mock

import testkit

HERE = Path(__file__).resolve().parent
STUBBORN = "trap '' HUP TERM; echo ready; while :; do sleep 0.2; done"


def alive(pid):
    out = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")


def ports(pid):
    """Network sockets of a process: from lsof, on Linux from /proc — lsof is often not installed there."""
    if not Path("/proc/self/fd").is_dir():
        got = subprocess.run(["/usr/sbin/lsof", "-a", "-p", str(pid), "-i", "-nP"], capture_output=True, text=True)
        return got.stdout.splitlines()
    held = {os.readlink(fd) for fd in Path(f"/proc/{pid}/fd").iterdir()}
    rows = [row for name in ("tcp", "tcp6", "udp", "udp6") for row in Path(f"/proc/{pid}/net/{name}").read_text().splitlines()[1:]]
    return [row for row in rows if f"socket:[{row.split()[9]}]" in held]


def until(check, sec=8.0):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        if got := check():
            return got
        time.sleep(0.05)
    raise AssertionError(f"not seen within {sec} s")


@unittest.skipUnless(shutil.which("cargo"), "no cargo to build with")
class AgentTerm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.bin = testkit.build_into(Path(tmp.name))

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.work = Path(tmp.name) / "terms", Path(tmp.name) / "work"
        self.work.mkdir()
        self.env = {"HOME": tmp.name, "PATH": os.environ["PATH"], "SHELL": "/bin/sh", "AGENT_TERM_DIR": str(self.dir),
                    "OTHER_PANE_KEY": "foreign", "CLAUDECODE": "1"}
        self.addCleanup(self.close_all)

    def close_all(self):
        for t in self.call("terminal", "list")["terminals"]:
            self.raw("terminal", "close", "--terminal", t["handle"], "--json")

    def raw(self, *args, **kw):
        return subprocess.run([self.bin, *args], env=self.env, capture_output=True, text=True, timeout=30, **kw)

    def call(self, *args):
        got = json.loads(self.raw(*args, "--json").stdout)
        self.assertTrue(got["ok"], got)
        return got["result"]

    def start(self, command, title="t"):
        return self.call("terminal", "create", "--worktree", f"path:{self.work}", "--title", title, "--command", command)["terminal"]["handle"]

    def one(self, handle):
        return next((t for t in self.call("terminal", "list")["terminals"] if t["handle"] == handle), None)

    def screen(self, handle):
        return "\n".join(self.call("terminal", "read", "--terminal", handle, "--screen", "--limit", "60")["terminal"]["tail"])

    def shows(self, handle, text):
        return until(lambda: text in self.screen(handle))

    def state(self, handle):
        return next((a["state"] for a in self.call("agent", "list")["agents"] if a["paneKey"] == handle), None)

    def test_a_line_for_sh_runs_whatever_shell_the_person_has(self):
        line = "A='it''s' B=\"x y\" sh -c 'echo \"$A|$B|${AGENT_TERM_LINE:-gone}\" > out; echo ok!' && test -f out && echo done > end"
        for shell in ("/bin/sh", "/bin/zsh", "/bin/csh", "/bin/tcsh", shutil.which("fish")):
            if not shell or not Path(shell).exists():
                continue
            with self.subTest(shell=shell):
                self.env["SHELL"] = shell
                for name in ("out", "end"):
                    (self.work / name).unlink(missing_ok=True)
                self.start(line)
                until((self.work / "end").exists)
                self.assertEqual((self.work / "out").read_text(), "its|x y|gone\n")

    def test_csh_gives_its_own_settings(self):
        if not Path("/bin/tcsh").exists():
            self.skipTest("no tcsh")
        self.env["SHELL"] = "/bin/tcsh"
        home = Path(self.env["HOME"])
        (home / ".cshrc").write_text("setenv FROM_RC yes\n")
        (home / ".login").write_text("setenv FROM_LOGIN yes\n")
        self.start("echo $FROM_RC $FROM_LOGIN > out")
        until(lambda: (self.work / "out").exists() and (self.work / "out").read_text())
        self.assertEqual((self.work / "out").read_text(), "yes yes\n")

    def test_the_folder_is_not_taken_behind_a_link(self):
        there = self.work / "somebody"
        there.mkdir(mode=0o755)
        there.chmod(0o755)
        link = self.work / "link"
        link.symlink_to(there)
        for name in (str(link), f"{link}/"):
            got = json.loads(subprocess.run([self.bin, "terminal", "list", "--json"], env={**self.env, "AGENT_TERM_DIR": name}, capture_output=True, text=True).stdout)
            self.assertFalse(got["ok"], got)
        self.assertEqual(stat.S_IMODE(there.stat().st_mode), 0o755)

    def test_a_title_cannot_draw_in_the_window(self):
        self.start("sleep 30", title="a\x1b[2Jb\x07")
        self.assertEqual(self.call("terminal", "list")["terminals"][0]["title"], "a[2Jb")

    def test_rust_rules(self):
        got = subprocess.run(["cargo", "test", "--quiet"], cwd=HERE, capture_output=True, text=True)
        self.assertEqual(got.returncode, 0, got.stdout[-2000:] + got.stderr[-2000:])

    def test_five_at_once_outlive_their_creator(self):
        hs = [self.start(f"echo mine-{i}; pwd; exec cat", f"tïtle {i}") for i in range(5)]
        for i, h in enumerate(hs):  # the program that created them is gone
            self.call("terminal", "send", "--terminal", h, "--text", f"--enter {i}", "--enter")
            self.shows(h, f"--enter {i}")
            self.assertIn(f"mine-{i}", self.screen(h))
            self.assertIn("/work", self.screen(h))
        self.assertEqual({t["title"] for t in self.call("terminal", "list")["terminals"]}, {f"tïtle {i}" for i in range(5)})

    def test_shells_people_have(self):
        for shell in filter(os.path.exists, ("/bin/bash", "/bin/zsh")):
            with self.subTest(shell), mock.patch.dict(self.env, SHELL=shell):
                h = self.start("sleep 98 & echo in-$0; exec cat")
                self.shows(h, f"in-{shell}")
                t = self.one(h)
                self.call("terminal", "close", "--terminal", h)
                self.assertFalse(alive(t["childPid"]))

    def test_foreign_session_does_not_leak(self):
        h = self.start('echo "[$OTHER_PANE_KEY$CLAUDECODE]" "$AGENT_TERM_HANDLE"; exec cat')
        self.shows(h, f"[] {h}")

    def test_program_gets_cursor_position(self):
        h = self.start("printf 'ab\\033[6n'; exec cat -v")
        self.shows(h, "^[[1;3R")

    def test_multiline_text_is_one_paste(self):
        h = self.start("printf '\\033[?2004h'; echo ok; exec cat -v")
        self.shows(h, "ok")
        self.call("terminal", "send", "--terminal", h, "--text", "één\ntwee\x1b", "--enter")
        self.shows(h, "^[[201~")
        self.assertIn("^[[200~", self.screen(h))

    def test_state_from_hooks(self):
        h = self.start('while read -r e; do printf %s "$e" | "$AGENT_TERM_BIN" hook && echo "ok $e"; done')
        self.assertEqual(self.state(h), "unknown")
        steps = [("UserPromptSubmit", "working"), ("PermissionRequest", "waiting"), ("PostToolUse", "working"), ("Stop", "done")]
        for event, want in steps:
            body = {"hook_event_name": event, "tool_name": "Bash", "last_assistant_message": "größe", "tool_response": "x" * 200}
            self.call("terminal", "send", "--terminal", h, "--text", json.dumps(body), "--enter")
            until(lambda: self.state(h) == want)
        agent = self.call("agent", "list")["agents"][0]
        self.assertEqual(agent["lastAssistantMessage"], "größe")
        self.assertLess(abs(agent["updatedAt"] / 1000 - time.time()), 30)

    def test_state_from_the_program_itself(self):
        """Codex and Antigravity: OSC 7501. "Do you understand?" gets an answer, otherwise Antigravity stays silent."""
        h = self.start(r"""stty -echo; printf '\033]7501;?\033\\asked'; read -r got; echo "answer: $got" | tr -d '\033'
            printf '\033]7501;state=working:app=codex\033\\'; read -r x; printf '\033]7501;state=blocked:app=codex:kind=question\033\\'; cat""")
        self.shows(h, "asked")  # Enter before the question would be read as the answer
        self.call("terminal", "send", "--terminal", h, "--enter")
        until(lambda: self.state(h) == "working")
        self.assertIn("states=idle,working", self.raw("terminal", "read", "--terminal", h).stdout)
        self.call("terminal", "send", "--terminal", h, "--enter")
        until(lambda: self.state(h) == "waiting")
        self.assertEqual(self.call("agent", "list")["agents"][0]["agent"], "codex")

    def test_hook_outside_terminal_is_silent(self):
        got = self.raw("hook", input="not json")
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, "", ""))

    def test_close_leaves_no_process(self):
        kid_code = "import signal,time; [signal.signal(s, signal.SIG_IGN) for s in (1, 15)]; time.sleep(99)"
        code = f"import subprocess,sys; p=subprocess.Popen([sys.executable,'-c',{kid_code!r}],start_new_session=True); print('child',p.pid,flush=True); p.wait()"
        h = self.start(f"python3 -c {shlex.quote(code)} & {STUBBORN}")  # the child left for a session of its own, like the commands of Claude Code
        self.shows(h, "child")
        self.shows(h, "ready")
        kid = int(self.screen(h).split("child ")[1].split()[0])
        t = self.one(h)
        self.call("terminal", "close", "--terminal", h, "--tab")
        self.assertEqual([alive(p) for p in (kid, t["childPid"])], [False, False])
        until(lambda: not alive(t["pid"]))
        got = json.loads(self.raw("terminal", "close", "--terminal", h, "--json").stdout)
        self.assertIn("not found", got["error"]["message"])  # dispatch stop waits for these words
        self.assertEqual([p.name for p in self.dir.iterdir()], ["agent-term.log"])

    def test_crashed_holder_takes_only_its_terminal(self):
        a, b = self.start(STUBBORN), self.start("exec cat")
        self.shows(a, "ready")
        t = self.one(a)
        os.kill(t["pid"], signal.SIGKILL)
        until(lambda: self.one(a) is None)
        self.assertFalse(alive(t["childPid"]))  # the stubborn program did not stay an orphan
        self.call("terminal", "send", "--terminal", b, "--text", "alïve", "--enter")
        self.shows(b, "alïve")
        self.shows(self.start("echo näher; exec cat"), "näher")

    def test_a_copied_folder_does_not_stop_the_living(self):
        for i, command in enumerate((("terminal", "list"), ("agent", "list"), ("terminal", "close", "--terminal"))):
            with self.subTest(command=command):
                h = self.start("echo ready; exec cat")
                self.shows(h, "ready")
                t = self.one(h)
                copy = self.work / f"copy{i}"
                shutil.copytree(self.dir, copy, ignore=shutil.ignore_patterns("*.sock"))
                args = [*command, h] if command[-1] == "--terminal" else command
                got = json.loads(subprocess.run([self.bin, *args, "--json"], env={**self.env, "AGENT_TERM_DIR": str(copy)}, capture_output=True, text=True, timeout=30).stdout)
                self.assertTrue(alive(t["childPid"]), "the living program was stopped")
                self.assertTrue((copy / f"{h}.json").exists())
                if command == ("terminal", "list"):
                    self.assertEqual([x["verdict"] for x in got["result"]["terminals"]], ["unresponsive"])
                if command[1] == "close":
                    self.assertFalse(got["ok"], got)
                self.call("terminal", "send", "--terminal", h, "--text", "alïve", "--enter")
                self.shows(h, "alïve")

    def test_finished_program_keeps_its_last_screen(self):
        h = self.start("echo login faïled; exit 3")
        t = until(lambda: (x := self.one(h)) and x["verdict"] == "exited" and x)
        self.assertEqual(t["exitCode"], 3)
        self.assertIn("login faïled", self.screen(h))
        self.assertIsNone(self.state(h))
        self.assertFalse(json.loads(self.raw("terminal", "send", "--terminal", h, "--text", "x", "--json").stdout)["ok"])

    def test_only_for_its_user_and_no_port(self):
        h = self.start("exec cat")
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o700)
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in self.dir.iterdir()}, {0o600})
        self.assertEqual(ports(self.one(h)["pid"]), [])

    def test_past_lines_are_kept_up_to_the_ceiling(self):
        h = self.start("i=0; while [ $i -lt 3000 ]; do i=$((i+1)); echo línea-$i; done; echo größe; exec cat")
        self.shows(h, "größe")
        self.assertNotIn("línea-2900", self.screen(h))
        got = self.call("terminal", "read", "--terminal", h, "--limit", "300")["terminal"]
        self.assertEqual((got["returnedLineCount"], got["tail"][-1], got["tail"][-300], got["truncated"]), (300, "größe", "línea-2702", True))
        got = self.call("terminal", "read", "--terminal", h, "--limit", "9999")["terminal"]
        self.assertTrue(2000 <= got["returnedLineCount"] <= 2050, got["returnedLineCount"])

    def test_human_attaches_types_and_leaves(self):
        h = self.start("echo früher; i=0; while [ $i -lt 90 ]; do i=$((i+1)); echo $i; done; echo grüße; exec cat")
        self.shows(h, "grüße")
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("4H", 30, 90, 0, 0))
        p = subprocess.Popen([self.bin, "attach", h], env=self.env, stdin=slave, stdout=slave, stderr=slave)
        os.close(slave)
        self.addCleanup(os.close, master)
        self.addCleanup(p.kill)
        os.set_blocking(master, False)
        seen = bytearray()

        def sees(text):
            try:
                seen.extend(os.read(master, 65536))
            except BlockingIOError:
                pass
            return text.encode() in seen

        until(lambda: sees("grüße"))
        self.assertIn("früher".encode(), seen)  # left the screen before the person attached; they can scroll back
        os.write(master, "from ä person\r".encode())
        self.shows(h, "from ä person")
        os.write(master, b"\x1d")
        until(lambda: sees("Detached"))
        self.assertEqual(p.wait(5), 0)
        self.assertEqual(self.one(h)["verdict"], "running")
        self.assertIn("grüße", self.raw("terminal", "read", "--terminal", h).stdout)


if __name__ == "__main__":
    unittest.main()
