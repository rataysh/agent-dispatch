"""An exact replacement: once means once, and a refusal changes nothing."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / ".claude/hooks")]
import touched  # noqa: E402


def block(old, new):
    return f"<<<<<<< OLD\n{old}=======\n{new}>>>>>>> NEW\n"


class TestReplace(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "a.txt"
        self.file.write_bytes("one\ntwo\r\none more\nthree\ntwice\ntwice\nend".encode())
        self.file.chmod(0o755)

    def run_it(self, text, *more):
        return subprocess.run([sys.executable, "-B", str(HERE / "replace.py"), str(self.file), *more], input=text, capture_output=True, text=True)

    def test_all_blocks_go_in(self):
        p = self.run_it(block("one more\n", "ONE\n") + block("three\n", "") + block("end\n", "END\n"))
        self.assertEqual((p.returncode, self.file.read_bytes()), (0, b"one\ntwo\r\nONE\ntwice\ntwice\nEND"), p.stderr)
        self.assertTrue(os.access(self.file, os.X_OK))
        self.assertEqual(len(list(self.file.parent.iterdir())), 1)

    def test_zero_two_and_broken_blocks_change_nothing(self):
        was = self.file.read_bytes()
        good = block("three\n", "3\n")
        for text, why in ((block("four\n", "4\n"), "found 0 times"), (block("twice\n", "x\n"), "found 2 times (lines 5, 6)"), (good + block("twice\n", "x\n"), "block 2"), (block("", "x\n"), "empty"),
                          ("", "no blocks"), ("<<<<<<< OLD\nthree\n", "not closed"), ("three\n" + good, "outside"), (block("three\n=======\n", "x\n"), "second ======="), (good + good, "found 0 times")):
            p = self.run_it(text)
            self.assertEqual((p.returncode, self.file.read_bytes()), (1, was), text)
            self.assertIn(why, p.stderr)
        self.assertEqual(self.run_it(block("twice\n", "x\n"), "--times", "2").returncode, 0)

    def test_the_guards_see_what_it_writes(self):
        for argv in (["python3", "tools/replace/replace.py", "x/a.md"], ["python3", "-B", "/h/replace.py", "--times", "2", "x/a.md"], ["tools/replace/replace.py", "x/a.md"]):
            self.assertEqual(touched.writes_to(argv), ["x/a.md"], argv)
            self.assertEqual([p for p, _ in touched.touched(argv, self.file.parent)], [Path(os.path.realpath(self.file.parent)) / "x/a.md"], argv)

    def test_whole_lines_only_and_windows_line_ends(self):
        self.file.write_bytes(b"xfoo\r\nbar\r\n")
        p = self.run_it(block("foo\n", "x\n"))
        self.assertEqual((p.returncode, self.file.read_bytes()), (1, b"xfoo\r\nbar\r\n"))
        self.assertEqual((self.run_it(block("bar\n", "a\nb\n")).returncode, self.file.read_bytes()), (0, b"xfoo\r\na\r\nb\r\n"))
        self.file.write_bytes(b"a\r\nend")
        self.assertEqual((self.run_it(block("end\n", "END\n")).returncode, self.file.read_bytes()), (0, b"a\r\nEND"))

    def test_a_file_without_a_line_break_at_the_end(self):
        """Its last line is an ordinary line: found as often as it is there, never inside another one."""
        for was, old, times, want in (("endless\nend", "end\n", 1, "endless\nE"), ("endless\nend", "end\n", 2, None), ("end\nx\nend", "end\n", 1, None), ("end\nx\nend", "end\n", 2, "E\nx\nE"), ("f {\n  if {\n  }\n}", "}\n", 1, "f {\n  if {\n  }\nE"),
                                      ("end\r\nx\r\nend", "end\n", 1, None), ("end\r\nx\r\nend", "end\n", 2, "E\r\nx\r\nE"), ("x\nend", "end\n\n", 1, None)):
            with self.subTest(was=was, times=times):
                self.file.write_bytes(was.encode())
                p = self.run_it(block(old, "E\n"), "--times", str(times))
                self.assertEqual((p.returncode, self.file.read_bytes().decode()), (0, want) if want else (1, was), p.stderr)

    def test_places_that_overlap_are_refused(self):
        self.file.write_bytes(b"a\na\na\n")
        p = self.run_it(block("a\na\n", "X\n"), "--times", "2")
        self.assertEqual((p.returncode, self.file.read_bytes()), (1, b"a\na\na\n"))
        self.assertIn("overlap", p.stderr)


if __name__ == "__main__":
    unittest.main()
