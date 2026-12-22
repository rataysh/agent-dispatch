"""Tests for tools/repo-hygiene: pure checks on file lists, git only where needed."""
import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check
import checks
import repo_map
from checks import Code

MAP = '**Map:** [rules](CLAUDE.md) · [the same](CLAUDE.md). Every folder has its own `CLAUDE.md`.'
GOOD_MODULE = '# tools/x — tool X\n\ndetails\n'


def fake(texts):
    """Return (files, read) for a dict path -> text."""
    return sorted(texts), lambda path: texts.get(path, '')


def codes(findings):
    return [finding.code for finding in findings]


class ModuleDescTests(unittest.TestCase):
    def test_good_header_passes_and_root_is_ignored(self):
        files, read = fake({'CLAUDE.md': 'anything', 'tools/x/CLAUDE.md': GOOD_MODULE})
        self.assertEqual(checks.check_module_desc(files, read), [])

    def test_bad_header_and_too_long(self):
        texts = {'tools/x/CLAUDE.md': '# X\n', 'tools/y/CLAUDE.md': '# tools/y — ok\n' + 'line\n' * 40,
                 'tools/z/CLAUDE.md': '# tools/other — wrong folder\n'}
        found = checks.check_module_desc(*fake(texts))
        self.assertEqual(sorted(f.path for f in found),
                         ['tools/x/CLAUDE.md', 'tools/y/CLAUDE.md', 'tools/z/CLAUDE.md'])


class RefNameTests(unittest.TestCase):
    def test_bad_names_found_recursively(self):
        files = ['Design/References/hero-candidate.png', 'projects/g/Design/References/ui/a-Retry2.png',
                 'Design/References/hero.png', 'docs/proposal.md']
        found = checks.check_ref_names(files)
        self.assertEqual([f.path for f in found], files[:2])


class ProjectReferencesTests(unittest.TestCase):
    def test_project_references_any_depth(self):
        files = ['projects/demo-a/Design/References/2026-10-25-x/hero-attempt3.png',
                 'projects/demo-a/Design/References/CLAUDE.md',
                 'projects/demo-c/Design/References/candidate.png',
                 'projects/demo-a/docs/attempts.md']
        self.assertEqual([f.path for f in checks.check_ref_names(files)], [files[0], files[2]])


class BrokenLinkTests(unittest.TestCase):
    def test_existing_targets_pass(self):
        texts = {'docs/a.md': '[b](b.md) [dir](../tools/) [anchor](#x) [web](https://x.io) [m](mailto:a@b)'
                              ' [sec](b.md#part) [root](/tools/t.py) [sp](my%20file.md)',
                 'docs/b.md': '', 'docs/my file.md': '', 'tools/t.py': ''}
        self.assertEqual(checks.check_broken_links(*fake(texts)), [])

    def test_missing_targets_found(self):
        texts = {'docs/a.md': 'x\n[gone](gone.md) [dir](../nodir/)\n```\n[code](skip.md)\n```\n`[i](skip.md)`'}
        found = checks.check_broken_links(*fake(texts))
        self.assertEqual([f.path for f in found], ['docs/a.md:2', 'docs/a.md:2'])

    def test_work_skipped(self):
        texts = {'work/e/EPIC.md': '[x](gone.md)'}
        self.assertEqual(checks.check_broken_links(*fake(texts)), [])

    def test_removed_decisions_journal_is_checked(self):
        texts = {'docs/game/decisions.md': '[x](gone.md)'}
        self.assertEqual(codes(checks.check_broken_links(*fake(texts))), [Code.BROKEN_LINK])

    def test_project_docs_links(self):
        texts = {'projects/g/docs/a.md': '[b](b.md) [gdd](../../../docs/game/GDD.md)', 'projects/g/docs/b.md': ''}
        found = checks.check_broken_links(*fake(texts))
        self.assertEqual([f.path for f in found], ['projects/g/docs/a.md:1'])


class StalePhraseTests(unittest.TestCase):
    def test_phrases_any_case(self):
        texts = {'docs/a.md': 'current Candidate\nok\nCURRENT candidate', 'skills/s/SKILL.md': 'Current candidate'}
        found = checks.check_stale_phrases(*fake(texts))
        self.assertEqual([f.path for f in found], ['docs/a.md:1', 'docs/a.md:3', 'skills/s/SKILL.md:1'])

    def test_excluded_places(self):
        texts = {'work/e/x.md': 'Current candidate',
                 'tools/repo-hygiene/README.md': 'Current candidate', 'docs/a.txt': 'Current candidate'}
        self.assertEqual(checks.check_stale_phrases(*fake(texts)), [])


class StackJunkTests(unittest.TestCase):
    def test_junk_of_a_stack_found(self):
        files = ['projects/g/Scenes/Tmp123.scene', 'Scenes/Tmp.scene.meta', 'projects/g/Scenes/Main.scene']
        self.assertEqual([f.path for f in checks.check_stack_junk(files, [('Scenes/Tmp*', 'delete')])], files[:2])
        self.assertEqual(checks.check_stack_junk(files, []), [])


class EpicFolderTests(unittest.TestCase):
    def test_any_dated_folder_found_once(self):
        files = ['work/2026-10-01-a/EPIC.md', 'work/2026-10-01-a/tasks/1-x.md', 'work/2026-12-17-b/notes.json',
                 'work/_template/lead.md', 'work/problems/2026-12-18-lead-x.md', 'work/CLAUDE.md']
        self.assertEqual([f.path for f in checks.check_epic_folders(files)],
                         ['work/2026-10-01-a/', 'work/2026-12-17-b/'])


class DeferredTests(unittest.TestCase):
    def test_patterns_move_findings_to_review(self):
        patterns = checks.parse_deferred('# comment\nprojects/*/Assets/**\n\ndocs/u.md  # tail\n')
        self.assertEqual(patterns, ['projects/*/Assets/**', 'docs/u.md'])
        deferred = checks.Finding(Code.STACK_JUNK, 'projects/g/Assets/sub/Tmp.scene', '')
        linked = checks.Finding(Code.BROKEN_LINK, 'docs/u.md:3', '')
        error = checks.Finding(Code.BROKEN_LINK, 'docs/v.md:3', '')
        notice = checks.Finding(Code.MODULE_TOUCHED, 'tools/x/CLAUDE.md', '')
        errors, review = checks.split_findings([deferred, linked, error, notice], patterns)
        self.assertEqual(errors, [error])
        self.assertEqual(review, [deferred, linked, notice])


class ModuleTouchedPureTests(unittest.TestCase):
    def test_nearest_module_wins(self):
        files = ['tools/CLAUDE.md', 'tools/x/CLAUDE.md', 'tools/x/a.py', 'tools/b.py']
        found = checks.check_module_touched(files, ['tools/x/a.py'])
        self.assertEqual([f.path for f in found], ['tools/x/CLAUDE.md'])
        self.assertEqual(checks.check_module_touched(files, ['tools/x/a.py', 'tools/x/CLAUDE.md']), [])


class MapPureTests(unittest.TestCase):
    def test_table_includes_project_modules(self):
        files, read = fake({'tools/x/CLAUDE.md': GOOD_MODULE, 'docs/CLAUDE.md': '# docs — documents | all\n',
                            'projects/g/CLAUDE.md': '# projects/g — game G\n'})
        table = repo_map.build_table(files, read)
        self.assertEqual(table.splitlines()[2:], ['| [docs/](docs/CLAUDE.md) | documents \\| all |',
                                                  '| [projects/g/](projects/g/CLAUDE.md) | game G |',
                                                  '| [tools/x/](tools/x/CLAUDE.md) | tool X |'])

    def test_agents_has_one_line_instead_of_table(self):
        self.assertEqual(repo_map.check_map('# A\n\n' + MAP + '\n'), [])
        for other in ('**Carte :** [a](a.md)', '**Map:** no links', 'Map: [a](a.md)', '- **Map:** [a](a.md)', '**The map:** [a](a.md)'):
            self.assertEqual(codes(repo_map.check_map('# A\n' + other + '\n')), [Code.MAP], other)
        self.assertEqual(repo_map.check_map('# A\n**Übersicht:** [a](a.md) · [b](b/c.md)\n'), [], 'the word may be in any language')
        self.assertEqual(codes(repo_map.check_map('# A\n')), [Code.MAP])
        self.assertEqual(codes(repo_map.check_map(None)), [Code.MAP])
        old = '# A\n' + MAP + '\n<!-- repo-map:begin -->\n| t |\n<!-- repo-map:end -->\n'
        self.assertEqual(codes(repo_map.check_map(old)), [Code.MAP])


class GitRepoTests(unittest.TestCase):
    """Temporary git repository: module-touched, test-scene, map, end to end."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git('init', '-q', '-b', 'main')
        self.git('config', 'user.email', 't@t')
        self.git('config', 'user.name', 't')

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.root)] + list(args), check=True, capture_output=True)

    def write(self, path, text=''):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message)

    def run_cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.main(['--root', str(self.root)] + list(args))
        return code, out.getvalue()

    def clean_repo(self):
        self.write('tools/x/CLAUDE.md', GOOD_MODULE)
        self.write('tools/x/a.py')
        self.write('tools/x/test_a.py')
        self.write('docs/a.md', '[x](../tools/x/a.py)')
        self.write('CLAUDE.md', '# Agents\n\n' + MAP + '\n')
        self.commit('base')

    def test_map_prints_table_and_clean_exit_zero(self):
        self.clean_repo()
        code, out = self.run_cli('map')
        self.assertEqual(code, 0)
        self.assertIn('| [tools/x/](tools/x/CLAUDE.md) | tool X |', out)
        self.assertEqual((self.root / 'CLAUDE.md').read_text(encoding='utf-8'),
                         '# Agents\n\n' + MAP + '\n')
        code, out = self.run_cli()
        self.assertEqual(code, 0, out)
        self.assertIn('errors (0)', out)

    def test_map_missing_line_is_error(self):
        self.clean_repo()
        self.write('CLAUDE.md', '# Agents\n')
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        self.assertIn('map · CLAUDE.md', out)

    def test_module_touched_notice_does_not_fail(self):
        self.clean_repo()
        self.git('checkout', '-q', '-b', 'feature')
        self.write('tools/x/a.py', 'changed')
        self.commit('touch module')
        code, out = self.run_cli('--base', 'main')
        self.assertEqual(code, 0, out)
        self.assertIn('module-touched · tools/x/CLAUDE.md', out)
        self.write('tools/x/CLAUDE.md', GOOD_MODULE + 'more\n')
        self.commit('update doc')
        code, out = self.run_cli('--base', 'main')
        self.assertNotIn('module-touched', out)

    def test_stack_junk_error_and_deferred(self):
        self.clean_repo()
        self.write('stacks/engine/stack.json', '{"marker": "S", "junk": [{"glob": "Scenes/Tmp*", "why": "delete"}]}')
        self.write('Scenes/Tmp1.scene')
        self.write('projects/g/Scenes/Tmp2.scene')
        self.write('projects/deferred.txt', 'stack-junk:projects/*/Scenes/**\n')
        self.commit('scenes')
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        errors, review = out.split('review (')
        self.assertIn('stack-junk · Scenes/Tmp1.scene', errors)
        self.assertIn('stack-junk · projects/g/Scenes/Tmp2.scene', review)

    def test_end_to_end_all_errors(self):
        self.clean_repo()
        self.write('tools/y/CLAUDE.md', '# wrong\n')
        self.write('Design/References/a-variant.png')
        self.write('docs/b.md', '[gone](gone.md)\nCurrent candidate')
        self.write('work/2026-10-01-old/EPIC.md', '# Old · status: delivered')
        self.write('tools/z/long.py', 'x\n' * 301)
        self.write('work/problems/note.md')
        self.write('CLAUDE.md', '# Agents\n')
        self.git('add', '-A')
        old = '2026-10-01T12:00:00'
        subprocess.run(['git', '-C', str(self.root), 'commit', '-q', '-m', 'mess'], check=True,
                       capture_output=True, env=dict(os.environ, GIT_COMMITTER_DATE=old, GIT_AUTHOR_DATE=old))
        code, out = self.run_cli()
        self.assertEqual(code, 1)
        for name in ['map', 'module-desc', 'ref-name', 'broken-link', 'stale-phrase', 'old-epic',
                     'long-file', 'untested-tool', 'problem-file']:
            self.assertIn(name + ' · ', out)


if __name__ == '__main__':
    unittest.main()
