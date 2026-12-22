#!/usr/bin/env python3
"""Repository hygiene check: stale docs, broken links, leftover files, module map.

Usage:
  check.py [--base <ref>] [--merge] [--root <dir>] [--project-repo]
  check.py map [--root <dir>]
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / 'stack')]
import checks
import code_checks
import repo_map
import traits

DEFERRED = ('tools/repo-hygiene/deferred.txt', 'projects/deferred.txt')  # shared tools; projects of this workshop


def git(root, *args):
    result = subprocess.run(['git', '-C', str(root)] + list(args),
                            capture_output=True, text=True, check=True)
    return result.stdout


def repo_root(explicit):
    if explicit:
        return Path(explicit).resolve()
    return Path(git(Path.cwd(), 'rev-parse', '--show-toplevel').strip())


def list_files(root):
    """Return (files, absent).

    files: tracked plus untracked-not-ignored files that exist on disk;
    absent: set of tracked files left out by sparse checkout (skip-worktree, tag S).
    """
    output = git(root, 'ls-files', '-t', '-z', '--cached', '--others', '--exclude-standard')
    files, absent = set(), set()
    for entry in filter(None, output.split('\0')):
        tag, name = entry.split(' ', 1)
        if os.path.isfile(root / name):
            files.add(name)
        elif tag == 'S':
            absent.add(name)
    return sorted(files), absent


def reader(root):
    def read(path):
        try:
            return (root / path).read_text(encoding='utf-8', errors='replace')
        except OSError:
            return ''
    return read


def changed_files(root, base):
    output = git(root, 'diff', '--name-only', base + '...HEAD')
    return [line for line in output.splitlines() if line]


def print_section(title, findings):
    print('%s (%d):' % (title, len(findings)))
    for finding in findings:
        print('  %s · %s · %s' % (finding.code.value, finding.path, finding.action))


def run_all(files, read, changed=None, absent=frozenset(), junk=()):
    findings = []
    findings += checks.check_module_desc(files, read)
    findings += checks.check_ref_names(files)
    findings += checks.check_broken_links(files, read, absent)
    findings += checks.check_stale_phrases(files, read)
    findings += checks.check_stack_junk(files, junk)
    findings += code_checks.check_long_files(files, read)
    findings += code_checks.check_untested_tools(files, read, absent)
    findings += code_checks.check_problem_files(files, read)
    findings += checks.check_epic_folders(files + sorted(absent))
    if changed is not None:
        findings += checks.check_module_touched(files + sorted(absent), changed)
    return findings


def run_check(root, base, hub=None):
    files, absent = list_files(root)
    read = reader(root)
    rules = root / 'CLAUDE.md'
    rules_text = read('CLAUDE.md') if rules.is_file() else None
    changed = changed_files(root, base) if base else None
    findings = [] if hub else repo_map.check_map(rules_text)
    junk = [(j['glob'], j['why']) for stack in traits.on_disk(hub or root) for j in stack['junk']]
    findings += run_all(files, read, changed, absent, junk)
    patterns = [] if hub else [p for name in DEFERRED for p in checks.parse_deferred(read(name))]
    errors, review = checks.split_findings(findings, patterns)
    print_section('errors', errors)
    print_section('review', review)
    if not checks.speech:
        print('not checked: stale phrases and the Protection line, tools/dispatch is not beside this check')
    return 1 if errors else 0


def run_map(root):
    print(repo_map.build_table(list_files(root)[0], reader(root)))
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description='Repository hygiene check')
    parser.add_argument('command', nargs='?', choices=['map'], help='print the module map')
    parser.add_argument('--base', help='git ref for module-touched notices')
    parser.add_argument('--merge', action='store_true',
                        help='no effect: passed by dispatch merge')
    parser.add_argument('--root', help='repository root (default: git toplevel)')
    parser.add_argument('--project-repo', action='store_true',
                        help='--root is a repository of projects, not a hub: no map line in CLAUDE.md, stacks of this hub')
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(sys.argv[1:] if argv is None else argv)
    root = repo_root(args.root)
    if args.command == 'map':
        return run_map(root)
    return run_check(root, args.base, Path(__file__).resolve().parents[2] if args.project_repo else None)


if __name__ == '__main__':
    sys.exit(main())
