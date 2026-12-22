"""dispatch backlog: reading backlogs of different forms, projects without the file, a sparse copy."""
import contextlib
import importlib.machinery
import importlib.util
import io
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import backlog  # noqa: E402
import dispatch_core as core  # noqa: E402
import test_dispatch as td  # noqa: E402

GAME = """# Shark backlog

A note to the file.

## Next

- **Chapter 2 "The Shark".** The fin pushes the edge.
    Where to start: [the idea](demo-a.md).
    - nested items are not shown
- **Hashtags:** check the [list](a.md) in `the app`. The order is in README.

## Later

Empty.

## Postponed

- The threat "flight" (a raw
    idea): runners fly. Whoever misses is eaten.
1. numbered
"""


class Parse(unittest.TestCase):
    def test_sections_and_titles(self):
        self.assertEqual(backlog.parse(GAME), {"name": "Shark backlog", "note": "", "sections": [
            ("Next", ["Chapter 2 \"The Shark\"", "Hashtags: check the list in the app"]),
            ("Later", []),
            ("Postponed", ["The threat \"flight\" (a raw idea): runners fly", "numbered"])]})

    def test_whole_file_note_groups_and_code(self):
        got = backlog.parse("# B\n\n**Postponed, do not take.** Why.\n\n## If we return\n\n**Promotion**\n- Languages\n\n"
                            "```\n- not an item\n## not a section\n```\n### Look\n- Atlas\n")
        self.assertEqual(got["note"], "Postponed, do not take.")
        self.assertEqual(got["sections"], [("If we return", ["Languages", "Atlas"])])

    def test_odd_files(self):
        self.assertEqual(backlog.parse(""), {"name": "", "note": "", "sections": []})
        self.assertEqual(backlog.parse("- no section\n")["sections"], [("", ["no section"])])
        self.assertEqual(len(backlog.title("word " * 60)), backlog.TITLE_LEN)


class Summary(td.Base):
    def setUp(self):
        super().setUp()
        for rel, text in {"docs/backlog.md": "# Shared\n## To do\n\nEmpty.\n",
                          "projects/demo-a/docs/backlog.md": GAME}.items():
            (self.hub / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.hub / rel).write_text(text)
        (self.hub / "projects/empty").mkdir()

    def test_all_projects(self):
        out = backlog.summary(self.sh, self.hub)
        self.assertEqual(out[:5], ["## hub · Shared", "To do: empty", "", "## demo-a · Shark backlog", "Next: 2"])
        self.assertEqual(out[-1], "## empty · no backlog")

    def test_one_project_and_unknown(self):
        self.assertEqual(backlog.summary(self.sh, self.hub, "empty"), ["## empty · no backlog"])
        with self.assertRaisesRegex(LookupError, "no project demo-x"):
            backlog.summary(self.sh, self.hub, "demo-x")

    def test_light_copy_reads_git(self):
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(self.hub)]
        for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        for path in ("docs/backlog.md", "PROJECT.md"):
            (self.hub / "projects/demo-a" / path).unlink()
        (self.hub / "projects/demo-a/docs").rmdir()
        (self.hub / "projects/demo-a").rmdir()
        self.assertIn("## demo-a · Shark backlog", backlog.summary(self.sh, self.hub))

    def test_cli(self):
        path = Path(__file__).with_name("dispatch")
        loader = importlib.machinery.SourceFileLoader("dispatch_cli_backlog", str(path))
        cli = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(cli)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(core, "HUB", self.hub), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["backlog", "demo-a"]), 0)
            self.assertEqual(cli.main(["backlog", "demo-x"]), 1)
        self.assertIn("Chapter 2 \"The Shark\"", out.getvalue())
        self.assertIn("no project demo-x", err.getvalue())


if __name__ == "__main__":
    unittest.main()
