"""look.py: the screen of an agent and a small file of its copy, also from a helper; nothing secret on the way."""
import base64
import ipaddress
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "testdata")]
import dispatch_core as core  # noqa: E402
import errands  # noqa: E402
import link  # noqa: E402
import look  # noqa: E402
import machines  # noqa: E402
import orders  # noqa: E402
import redact  # noqa: E402
import test_dispatch as td  # noqa: E402
import two  # noqa: E402

KEY = "sk-" + "a1B2" * 12
MAIL = "somebody.long" + "@mail.example.com"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 400


class TestTogether(two.Two):
    def test_the_screen_and_a_picture_come_from_the_helper(self):
        self.connect()
        rid = self.begin("--on", "book")["run_id"]
        said = self.dispatch("screen", rid)
        self.assertIn("Allow this command?", said)
        self.assertIn("book", said)

        copy = Path(core.load_run(self.far, rid)["repo_copy"])
        (copy / "art").mkdir()
        (copy / "art/gate.png").write_bytes(PNG)
        said = self.dispatch("file", rid, copy / "art/gate.png")
        got = self.paths.state / "files" / rid / "repos/toys/art/gate.png"
        self.assertIn(str(got), said)
        self.assertEqual(got.read_bytes(), PNG)
        outside = self.root / "outside.txt"
        outside.write_text("x")
        done = self.tried("file", rid, outside)
        self.assertEqual(done.returncode, 1)
        self.assertIn("book:", done.stderr)
        self.assertEqual([p.name for p in (self.paths.state / "files" / rid).rglob("*")], ["repos", "toys", "art", "gate.png"])

    def test_the_agents_own_report_comes_to_the_main_computer(self):
        self.connect()
        rid = self.begin("--on", "book")["run_id"]
        (self.far.state / "reports").mkdir(exist_ok=True)
        (self.far.state / "reports" / f"{rid}.md").write_text("the gate is drawn\n")
        self.until(lambda: (self.paths.state / "reports" / f"{rid}.md").is_file(), "the report has not come")


class Far(td.Base):
    def setUp(self):
        super().setUp()
        self.paths.ensure()
        self.now = time.time()
        core.write_json(machines.folder(self.paths.state) / "book/known.json", {})
        self.run_ = {"run_id": "demo-1-book", "project": "demo", "title": "Storm", "role": "lead", "state": "running", "worktree": "/there", "branch": "run/x", "terminal": "own_f1", "pane": "f1", "started": core.now_iso()}

    def screen(self, *tail, state="waiting", status="running"):
        """The helper's word, as an older version there sends it: nothing is hidden yet."""
        shown = {"screens": {"demo-1-book": {"status": status, "tail": list(tail)}}} if tail else {}
        link.take(self.paths, "book", {"v": machines.PROTOCOL, "at": self.now, "runs": [self.run_], "snap": {
            "terminals": {"own_f1": {"handle": "own_f1", "paneKey": "f1"}}, "agents": [{"paneKey": "f1", "state": state, "updatedAt": self.now * 1000}], **shown}}, self.now)
        return core.load_run(self.paths, "demo-1-book")


class TestScreen(Far):
    def test_nothing_secret_is_shown_told_or_kept(self):
        run = self.screen(f"Signed in as {MAIL}", f"│ use {KEY} for this? │", "› 1. Yes", "  2. No")
        events = " ".join(core.detect_events(self.paths, core.snapshot(self.sh, self.paths), {}, self.now, reason=lambda r: core.screen_reason(self.sh, r, self.paths)))
        kept = (machines.folder(self.paths.state) / "book/snap.json").read_text()
        for text in ("\n".join(look.screen(self.sh, self.paths, run["run_id"])), events, kept):
            self.assertNotIn(KEY, text)
            self.assertNotIn(MAIL, text)
            self.assertIn("[hidden] for this?", text)

    def test_the_question_of_codex_is_recognised(self):
        """Its mark of the chosen answer is › and not ❯."""
        run = self.screen("Update available", "Install the new version?", "› 1. Update now", "  2. Skip")
        self.assertIn("Install the new version?", core.screen_reason(self.sh, run, self.paths))

    def test_an_unknown_screen_names_the_command(self):
        self.assertIn("dispatch screen demo-1-book", core.screen_reason(self.sh, self.screen("Press enter to continue"), self.paths))

    def test_how_old_the_picture_is(self):
        run = self.screen("Press enter")
        with mock.patch.object(machines, "seen", lambda *a: self.now - 4000):
            self.assertIn("silent since", look.screen(self.sh, self.paths, run["run_id"])[0])

    def test_a_working_agent_is_asked_for_its_screen(self):
        run = self.screen(state="working")
        with mock.patch.object(orders, "do", return_value={"status": "running", "tail": ["busy", MAIL]}) as asked:
            said = "\n".join(look.screen(self.sh, self.paths, run["run_id"]))
        self.assertEqual(asked.call_args.args[2], "screen")
        self.assertIn("busy", said)
        self.assertNotIn(MAIL, said)

    def test_an_agent_sees_only_its_own_helpers(self):
        run = self.screen("Press enter")
        for env, fine in (({"UML_ROLE": "lead", "UML_RUN": "other"}, False), ({"UML_ROLE": "research", "UML_RUN": "r"}, False)):
            with mock.patch.dict(os.environ, env), self.assertRaisesRegex(core.DispatchError, "its own helpers"):
                look.screen(self.sh, self.paths, run["run_id"])
        core.save_run(self.paths, {**run, "parent": "mine"})
        with mock.patch.dict(os.environ, {"UML_ROLE": "lead", "UML_RUN": "mine"}):
            self.assertTrue(look.screen(self.sh, self.paths, run["run_id"]))


class TestHidden(unittest.TestCase):
    def test_what_the_edge_of_the_screen_has_cut(self):
        for secret in (KEY, MAIL, "ey" + "J" + "a1B2" * 30 + "." + "c3D4" * 30 + "." + "e5" * 10):
            for cut in (6, min(len(secret) // 2, 77), min(len(secret) - 6, 77)):
                first = "x" * (78 - cut) + " " + secret[:cut]
                rest = [secret[i:i + 79] for i in range(cut, len(secret), 79)]
                out = "\n".join(redact.screen([f"│{x:<79}│" for x in (first, *rest)] + ["│ go on │"]))
                for piece in (secret[:cut], *rest):
                    self.assertNotIn(piece, out, (secret[:6], cut))
                self.assertIn("go on", out)

    def test_an_address_of_tailscale(self):
        first = ipaddress.ip_address(0x64400000)  # the range every Tailscale network shares, 2**22 addresses: its edges, nobody's own
        last, name = first + 2**22 - 1, "board.tail1234.ts.net"
        for address in (f"{first}", f"{first + 1}:8377", f"http://{last}/page", f"me@{first + 1}", name, f"https://{name}:8443/x", "fd7a:115c:a1e0::1"):
            out = redact.redact(f"open {address} now")
            self.assertEqual(out, "open [inner address] now", address)
        for plain in (f"{first - 1}", f"{last + 1}", "version 1.100.64", "lib/parts.net.js", "100.64 MB"):
            self.assertEqual(redact.redact(plain), plain)
        cut = redact.screen([f"│{'x' * 60} {'http://' + name[:10]}│", f"│{name[10:] + '/page go on':<76}│"])
        self.assertNotIn(name[10:], "".join(cut))
        self.assertIn("go on", cut[1])

    def test_an_ordinary_screen_stays(self):
        lines = ["Do you want to run", "  npm test -- --watch=false", "", "❯ 1. Yes", "  2. No, and tell what to do differently"]
        self.assertEqual(redact.screen(lines), lines)
        full = ["a long line of plain words that ends right at the edge of", "the window and goes on here"]
        self.assertEqual(redact.screen(full), full)


class TestFile(Far):
    def setUp(self):
        super().setUp()
        self.copy = Path(os.path.realpath(self.tmp.name)) / "copy"
        (self.copy / "repos/toys/.git").mkdir(parents=True)
        self.here = {**self.run_, "run_id": "demo-2", "worktree": str(self.copy), "repo_copy": str(self.copy / "repos/toys"), "cwd": str(self.copy / "repos/toys")}
        core.save_run(self.paths, self.here)

    def put(self, name, data=b"x"):
        path = self.copy / "repos/toys" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_only_a_small_file_of_the_copy(self):
        self.put("a/ok.png", PNG)
        self.assertEqual(base64.b64decode(look.read(self.here, "a/ok.png")["data"]), PNG)
        outside = Path(self.copy).parent / "secret.txt"
        outside.write_text("x")
        (self.copy / "repos/toys/way-out.png").symlink_to(outside)
        self.put("big.png", b"\0" * (look.MOST + 1))
        self.put(".env")
        self.put("note.txt", f"key {KEY}".encode())
        self.put(".git/config")
        os.mkfifo(self.copy / "repos/toys/pipe")
        for name in ("way-out.png", str(outside), "../../../secret.txt", "big.png", ".env", "note.txt", ".git/config", "a", "none.png", "pipe", ""):
            with self.subTest(name=name), self.assertRaises(core.DispatchError):
                look.read(self.here, name)

    def test_what_the_other_side_says_is_checked(self):
        run = self.screen()
        good = base64.b64encode(PNG).decode()
        for path, value in (("a.png", None), ("a.png", {"data": 5}), ("a.png", {"data": "%%%"}), ("a.png", {"data": base64.b64encode(b"\0" * (look.MOST + 1)).decode()}), ("..", {"data": good}), ("a/.ssh", {"data": good})):
            with self.subTest(path=path), mock.patch.object(orders, "do", return_value=value), self.assertRaises(core.DispatchError):
                look.file(self.paths, run["run_id"], path)
        self.assertFalse(list((self.paths.state / "files").rglob("*.*")))

    def test_two_files_of_one_name_do_not_replace_each_other(self):
        for name in ("a", "k"):
            self.put(f"{name}/x.json", name.encode())
            look.file(self.paths, "demo-2", f"{name}/x.json")
        (self.copy / "x.json").write_text("top")
        top = look.file(self.paths, "demo-2", "../../x.json")
        at = self.paths.state / "files/demo-2"
        self.assertEqual({p.relative_to(at).as_posix(): p.read_text() for p in at.rglob("*") if p.is_file()}, {"repos/toys/a/x.json": "a", "repos/toys/k/x.json": "k", "x.json": "top"})
        self.assertEqual(top, at / "x.json")
        full = look.file(self.paths, "demo-2", str(self.copy / "repos/toys/k/../a/x.json"))
        self.assertEqual(full, at / "repos/toys/a/x.json", "a full path and one from the project's folder lead to the same place")

    def test_a_folder_now_where_a_file_was_is_said(self):
        self.put("a", b"x")
        look.file(self.paths, "demo-2", "a")
        (self.copy / "repos/toys/a").unlink()
        self.put("a/x.json")
        with self.assertRaisesRegex(core.DispatchError, "not saved"):
            look.file(self.paths, "demo-2", "a/x.json")

    def test_the_name_never_leads_out_of_the_runs_folder(self):
        run = self.screen()
        with mock.patch.object(orders, "do", return_value={"data": base64.b64encode(PNG).decode()}):
            for path in ("/etc/x.png", "../../../../../../../../x.png", "a/../../../../../../x.png"):
                got = look.file(self.paths, run["run_id"], path)
                self.assertIn((self.paths.state / "files" / run["run_id"]).resolve(), got.resolve().parents, path)

    def test_one_run_does_not_fill_the_disk(self):
        with mock.patch.object(look, "ALL", len(PNG) + 10):
            self.put("a.png", PNG)
            self.put("b.png", PNG)
            look.file(self.paths, "demo-2", "a.png")
            look.file(self.paths, "demo-2", "a.png")  # the same again takes its own place
            with self.assertRaisesRegex(core.DispatchError, "together"):
                look.file(self.paths, "demo-2", "b.png")

    def test_the_helper_does_the_same_by_an_order(self):
        self.put("a.png", PNG)
        far = core.Paths(state=self.paths.state, hub=self.hub)
        self.assertEqual(base64.b64decode(errands.carry_out(self.sh, far, "file", {"run": "demo-2", "path": "a.png"})["data"]), PNG)
        self.assertTrue({"file", "screen"} <= set(errands.ORDERS))


if __name__ == "__main__":
    unittest.main()
