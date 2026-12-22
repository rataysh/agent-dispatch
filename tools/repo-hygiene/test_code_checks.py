"""Tests for code_checks: long files, tools without tests, problem files, deferral by code."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import code_checks
from checks import Code, Finding

PROBLEM = 'work/problems/2026-12-17-lead-short-name.md'


def fake(texts):
    return sorted(texts), lambda path: texts.get(path, '')


def paths(findings):
    return [finding.path for finding in findings]


class LongFileTests(unittest.TestCase):
    def test_limit_is_300_lines(self):
        texts = {'a.py': 'x\n' * 300, 'b.mjs': 'x\n' * 301, 'c.cs': 'x\n' * 300 + 'x', 'd.js': 'x\n' * 299 + 'x'}
        found = code_checks.check_long_files(*fake(texts))
        self.assertEqual(paths(found), ['b.mjs', 'c.cs'])
        self.assertEqual({f.code for f in found}, {Code.LONG_FILE})
        self.assertIn('301', found[0].action)

    def test_generated_vendor_and_non_code_are_not_read(self):
        files = ['dist/a.js', 'projects/g/dist/a.js', 'projects/g/node_modules/m/a.mjs', 'projects/g/Library/a.cs',
                 'projects/g/Temp/a.cs', 'projects/g/Builds/a.js', 'projects/g/Assets/Plugins/v/a.cs',
                 'lib/three.min.js', 'docs/a.md', 'a.png']
        self.assertEqual(code_checks.check_long_files(files, lambda path: self.fail('read ' + path)), [])

    def test_similar_folder_names_are_checked(self):
        files = ['src/distance/a.js', 'src/Plugins/a.cs', 'src/dist.js']
        self.assertEqual(paths(code_checks.check_long_files(files, lambda path: 'x\n' * 301)), files)


class UntestedToolTests(unittest.TestCase):
    def found(self, texts):
        return paths(code_checks.check_untested_tools(*fake(texts)))

    def test_scripts_without_tests_found_once_per_tool(self):
        texts = {'tools/a/a.py': '', 'tools/a/b.sh': '', 'tools/b/lib/x.mjs': '', 'tools/c/run': '#!/bin/sh\n',
                 'projects/g/tools/d/d.js': ''}
        self.assertEqual(self.found(texts), ['projects/g/tools/d', 'tools/a', 'tools/b', 'tools/c'])

    def test_every_test_name_counts_at_any_depth(self):
        for name in ['test_a.py', 'a_test.py', 'a.test.mjs', 'a.test.js', 'selftest.py', 'deep/er/selftest_x.py']:
            with self.subTest(name):
                self.assertEqual(self.found({'tools/a/a.py': '', 'tools/a/' + name: ''}), [])

    def test_lookalikes_are_not_tests(self):
        texts = {'tools/a/latest.py': '', 'tools/a/test_data.json': '', 'tools/a/tests/README.md': ''}
        self.assertEqual(self.found(texts), ['tools/a'])

    def test_out_of_scope(self):
        texts = {'tools/a.py': '', 'projects/g/tools/a.mjs': '', 'projects/g/prototypes/p/tools/x/a.py': '',
                 'tools/docs/README.md': 'text', 'src/tools/x/a.py': ''}
        self.assertEqual(self.found(texts), [])


class ProblemFileTests(unittest.TestCase):
    def found(self, texts):
        return paths(code_checks.check_problem_files(*fake(texts)))

    def test_protection_forms_pass(self):
        for line in ['- **Protection.** x', '- **Protection:** x', 'protection: x', '## PROTECTION', '**Protection**: x']:
            with self.subTest(line):
                self.assertEqual(self.found({PROBLEM: '# T\n' + line + '\n'}), [])

    def test_missing_protection(self):
        for text in ['', 'needs protection from a failure', 'Unprotection: x']:
            with self.subTest(text):
                self.assertEqual(self.found({PROBLEM: text}), [PROBLEM])

    def test_bad_names(self):
        for name in ['2026-13-01-lead-x.md', '2026-02-30-lead-x.md', '2026-12-17-lead.md', '2026-12-17-Lead-x.md',
                     'note.md', '2026-12-17-lead-.md', '2026-12-17-lead-tést.md']:
            path = 'work/problems/' + name
            with self.subTest(name):
                self.assertEqual(self.found({path: '**Protection:** x'}), [path])

    def test_other_files_ignored(self):
        texts = {'work/problems/CLAUDE.md': '', 'work/problems/README.md': '', 'work/problems/.gitkeep': '',
                 'work/e/problems/1-x.md': ''}
        self.assertEqual(self.found(texts), [])


class DeferredByCodeTests(unittest.TestCase):
    def split(self, text):
        findings = [Finding(Code.LONG_FILE, 'tools/a/a.py', ''), Finding(Code.BROKEN_LINK, 'tools/a/a.py:3', '')]
        errors, review = checks.split_findings(findings, checks.parse_deferred(text))
        return [f.code for f in errors], [f.code for f in review]

    def test_code_prefix_defers_only_that_code(self):
        self.assertEqual(self.split('long-file:tools/a/*.py  # debt\n'), ([Code.BROKEN_LINK], [Code.LONG_FILE]))

    def test_plain_glob_defers_everything(self):
        self.assertEqual(self.split('tools/a/*\n'), ([], [Code.LONG_FILE, Code.BROKEN_LINK]))

    def test_other_path_or_unknown_code_defers_nothing(self):
        for text in ['long-file:tools/b/*', 'long-fil:tools/a/*']:
            with self.subTest(text):
                self.assertEqual(self.split(text), ([Code.LONG_FILE, Code.BROKEN_LINK], []))


if __name__ == '__main__':
    unittest.main()
