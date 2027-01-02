"""The run of all tests: red when one is red, when there are none, and when a file has run nothing."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RUN = Path(__file__).resolve().with_name("run.py")
GOOD = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\nif __name__ == '__main__':\n    unittest.main()\n"


class TestRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def put(self, path, text=GOOD):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text)

    def run_all(self, *args):
        p = subprocess.run([sys.executable, "-B", str(RUN), "--root", str(self.root), *args], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_green_says_how_much_was_run(self):
        for path in (".claude/hooks/test_a.py", "stacks/web/hooks/test_b.py", "tools/x/test_c.py", "tools/x/deep/test_d.py"):
            self.put(path)
        self.put("tools/x/testdata/test_not_ours.py", "raise SystemExit(1)")
        code, said = self.run_all()
        self.assertEqual(code, 0, said)
        self.assertIn("passed: 4 files, 4 tests", said)

    def test_one_red_file_makes_it_red_and_is_named_last(self):
        self.put("tools/x/test_a.py")
        self.put("tools/x/test_bad.py", GOOD.replace("True)", "False, 'boom')"))
        code, said = self.run_all()
        self.assertEqual(code, 1)
        self.assertIn("boom", said)
        self.assertTrue(said.strip().splitlines()[-1].startswith("FAILED: tools/x/test_bad.py"), said)

    def test_no_tests_is_red(self):
        self.assertEqual(self.run_all()[0], 1)
        self.put("tools/x/test_a.py", "print('no main: nothing was run')\n")
        code, said = self.run_all()
        self.assertEqual(code, 1)
        self.assertIn("tools/x/test_a.py", said)
        self.put("tools/x/test_a.py", "import unittest\nif __name__ == '__main__':\n    unittest.main()\n")
        self.assertEqual(self.run_all()[0], 1)

    def test_a_file_that_never_ends_and_one_that_is_killed_are_red(self):
        self.put("tools/x/test_a.py", "import time\ntime.sleep(60)\n")
        self.put("tools/x/test_b.py", "import os\nos.kill(os.getpid(), 9)\n")
        code, said = self.run_all("--timeout", "1")
        self.assertEqual(code, 1)
        self.assertIn("test_a.py", said)
        self.assertIn("test_b.py", said.splitlines()[-1])

    def test_only_some(self):
        self.put("tools/x/test_a.py")
        self.put("tools/y/test_b.py", "raise SystemExit(1)")
        self.assertEqual(self.run_all("tools/x")[0], 0)
        self.assertEqual(self.run_all("tools/gone")[0], 1)


if __name__ == "__main__":
    unittest.main()
