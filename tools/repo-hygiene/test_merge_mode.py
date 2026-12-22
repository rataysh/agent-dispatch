"""Tests for `check.py --merge` and for sparse copies: a real temporary git repository."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check
from test_check import MAP


class RepoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 't@t')
        self.git('config', 'user.name', 't')
        self.write('CLAUDE.md', MAP + '\n')

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.root)] + list(args), check=True, capture_output=True)

    def write(self, path, text=''):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')

    def commit(self):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', 'x')

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.main(['--root', str(self.root)] + list(args))
        return code, out.getvalue()


class SparseTests(RepoCase):
    def sparse(self):
        self.write('docs/a.md', '[file](../projects/other/README.md) [dir](../projects/other/docs/)')
        self.write('docs/b.md', 'x')
        self.write('projects/other/README.md', '[gone](gone.md)')
        self.write('projects/other/docs/x.md', 'Current candidate')
        self.write('projects/other/big.py', 'x\n' * 301)
        self.write('projects/other/tools/t/a.py')
        self.write('projects/other/tools/t/test_a.py')
        self.write('work/notes/a.md', 'x')
        self.commit()
        self.git('sparse-checkout', 'set', '--no-cone', '/*', '!/projects/other/',
                 '/projects/other/tools/t/a.py')
        self.assertFalse((self.root / 'projects/other/README.md').exists())
        self.assertTrue((self.root / 'work/notes/a.md').exists())

    def test_absent_by_sparse_exists_but_is_not_checked(self):
        self.sparse()
        code, out = self.run_cli()
        self.assertEqual((code, out), (0, 'errors (0):\nreview (0):\n'))

    def test_file_deleted_in_worktree_is_still_missing(self):
        self.sparse()
        self.write('docs/a.md', '[b](b.md)')
        (self.root / 'docs/b.md').unlink()
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn('broken-link · docs/a.md:1', out)


class MergeFlagTests(RepoCase):
    def test_flag_is_accepted_and_hides_nothing(self):
        self.write('work/2026-10-01-old/EPIC.md', '# Old · status: delivered')
        self.commit()
        code, out = self.run_cli('--merge')
        self.assertEqual(code, 1)
        self.assertIn('old-epic · work/2026-10-01-old/', out.split('review (')[0])

    def test_other_findings_still_fail_merge(self):
        self.write('docs/a.md', '[gone](gone.md)')
        self.commit()
        self.assertEqual(self.run_cli('--merge')[0], 1)


if __name__ == '__main__':
    unittest.main()
