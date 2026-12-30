"""Only the link's key opens the connection, whatever the person's ssh config and agent hold. The server is a real sshd of this user on this computer."""
import getpass
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import assist  # noqa: E402
import ssh_line  # noqa: E402

SSHD = "/usr/sbin/sshd"


def run(*argv, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, **kw)


@unittest.skipUnless(Path(SSHD).exists() and shutil.which("ssh-agent"), "no sshd here")
class TestOnlyTheLinksKey(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # the path of a socket is short
        self.addCleanup(tmp.cleanup)
        self.at = Path(tmp.name).resolve()
        for name in ("host", "link", "own"):
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", self.at / name)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.let_in(link=True)
        self.write("sshd.conf", f"Port {self.port}\nListenAddress 127.0.0.1\nHostKey {self.at}/host\nAuthorizedKeysFile {self.at}/auth\nStrictModes no\nUsePAM no\nPidFile none\n")
        self.write("known", f"[127.0.0.1]:{self.port} {(self.at / 'host.pub').read_text()}")
        self.config = self.write("config", f"Host themain\n HostName 127.0.0.1\n Port {self.port}\n UserKnownHostsFile {self.at}/known\n IdentityFile {self.at}/own\n ControlPath {self.at}/shared\n")
        server = subprocess.Popen([SSHD, "-D", "-f", str(self.at / "sshd.conf")], stderr=subprocess.DEVNULL)
        self.addCleanup(server.wait)
        self.addCleanup(server.terminate)
        said = run("ssh-agent", "-a", self.at / "agent").stdout
        self.addCleanup(os.kill, int(re.search(r"SSH_AGENT_PID=(\d+)", said)[1]), 15)
        self.env = {**os.environ, "SSH_AUTH_SOCK": str(self.at / "agent")}
        run("ssh-add", "-q", self.at / "own", env=self.env)
        self.to = f"{getpass.getuser()}@themain"
        end = time.monotonic() + 10
        while time.monotonic() < end:
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return
            time.sleep(0.05)
        self.skipTest("sshd does not start here")

    def write(self, name: str, text: str) -> str:
        (self.at / name).write_text(text)
        return str(self.at / name)

    def let_in(self, link: bool) -> None:
        self.write("auth", (f'restrict,command="echo LINK" {(self.at / "link.pub").read_text()}' if link else "") + (self.at / "own.pub").read_text())

    def call(self) -> subprocess.CompletedProcess:
        return run(*ssh_line.command(str(self.at / "link"), self.to, self.config), env=self.env)

    def share(self) -> None:
        """The person's own connection to the same computer stays open for others to use."""
        run("ssh", "-F", self.config, "-o", "ControlMaster=yes", "-o", "ControlPersist=60", self.to, "true", env=self.env)
        self.addCleanup(run, "ssh", "-F", self.config, "-O", "exit", self.to)
        self.assertTrue((self.at / "shared").exists())

    def test_the_persons_key_in_the_config_and_in_the_agent_is_not_used(self):
        shell = run("ssh", "-F", self.config, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-i", self.at / "link", self.to, "echo", "SHELL", env=self.env)
        self.assertEqual(shell.stdout.strip(), "SHELL", "the trap itself: this is how it was called before")
        self.assertEqual(self.call().stdout.strip(), "LINK")

    def test_an_open_connection_of_the_person_is_not_used(self):
        self.share()
        self.assertEqual(self.call().stdout.strip(), "LINK")

    def test_a_link_key_that_is_not_let_in_opens_nothing(self):
        self.share()
        self.let_in(link=False)
        done = self.call()
        self.assertEqual((done.returncode, done.stdout), (ssh_line.OWN, ""))
        self.assertIn("does not let the link's key in", ssh_line.plain(done.stderr, done.returncode))

    def test_a_passphrase_the_agent_remembers_still_works(self):
        ask = Path(self.write("ask", "#!/bin/sh\necho secret-1\n"))
        ask.chmod(0o700)
        run("ssh-keygen", "-q", "-p", "-P", "", "-N", "secret-1", "-f", self.at / "link")
        self.assertEqual(self.call().returncode, ssh_line.OWN)
        run("ssh-add", "-q", self.at / "link", env={**self.env, "SSH_ASKPASS": str(ask), "SSH_ASKPASS_REQUIRE": "force"})
        self.assertEqual(self.call().stdout.strip(), "LINK")

    def test_a_jump_of_the_config_keeps_its_own_way(self):
        config = self.write("jump", "Host themain\n HostName 10.1.2.3\n ProxyJump a@one:23,b@two:24\n")
        way = ssh_line.way("me@themain", config)
        self.assertIn("hostname=10.1.2.3", way)
        self.assertIn(f"proxycommand=ssh -F {config} -J a@one:23 -l b -p 24 -W '[%h]:%p' two", way)
        self.assertIn(f"proxycommand=ssh -F {config} -W '[%h]:%p' ::1", ssh_line.way("me@themain", self.write("jump", "Host themain\n ProxyJump [::1]\n")))

    def test_through_a_jump_the_link_still_opens_with_its_own_key(self):
        def through(port: int) -> str:
            self.config = self.write("jump", f"Host themain\n HostName 127.0.0.1\n Port {self.port}\n ProxyJump {getpass.getuser()}@hop:{port}\nHost hop\n HostName 127.0.0.1\nHost *\n UserKnownHostsFile {self.at}/known\n IdentityFile {self.at}/own\n")
            return self.call().stdout.strip()
        self.assertEqual(through(self.port), "LINK")
        self.assertEqual(through(1), "", "it does go through the jump")


class TestPlainWords(unittest.TestCase):
    def test_a_shell_at_the_other_end_is_not_taken_for_an_answer(self):
        for script in ("echo 'usage: link source_file target_file' >&2; exit 64", "echo 'Welcome!'; sleep 20", "echo '[1]'; sleep 20"):
            with self.subTest(script), tempfile.TemporaryFile() as errors:
                line = assist.Line(["sh", "-c", script], errors)
                try:
                    with self.assertRaisesRegex(ConnectionError, "it was not the dispatcher"):
                        line.ask({"v": 1}, 10)
                finally:
                    line.close()

    def test_an_ordinary_end_is_not_taken_for_a_shell(self):
        for script, words in (("echo '** WARNING: connection is not using a post-quantum key exchange algorithm.' >&2", "the connection is closed"),
                              ("echo '** WARNING: not post-quantum' >&2; echo 'ssh: connect to host main: timed out' >&2; exit 255", "^ssh: connect to host main: timed out$")):
            with self.subTest(script), tempfile.TemporaryFile() as errors:
                line = assist.Line(["sh", "-c", "read x; " + script], errors)
                try:
                    with self.assertRaisesRegex(ConnectionError, words):
                        line.ask({"v": 1}, 10)
                finally:
                    line.close()

    def test_each_failure_says_what_it_is(self):
        for said, code, words in (("usage: link source_file target_file", 64, "it was not the dispatcher"), ("zsh:1: command not found: the-link", 127, "it was not the dispatcher"), ("Welcome to Ubuntu", None, "it was not the dispatcher"),
                                  ("me@main: Permission denied (publickey).", 255, "does not let the link's key in"), ("Host key verification failed.", 255, "not known here"),
                                  ("ssh: connect to host main port 22: Operation timed out", 255, "Operation timed out"), ("Traceback (most recent call last): KeyError", 1, "program failed on the main computer"),
                                  ("", 0, "the connection is closed")):
            with self.subTest(said):
                self.assertIn(words, ssh_line.plain(said, code))


if __name__ == "__main__":
    unittest.main()
