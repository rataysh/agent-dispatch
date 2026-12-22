"""Checks of code files, tool folders and problem notes: pure functions."""
from datetime import date
import posixpath
import re

from checks import Code, Finding, speech

LINE_LIMIT = 300
CODE_SUFFIXES = ('.js', '.mjs', '.cs', '.py')
GENERATED = re.compile(r'(^|/)(dist|node_modules|Library|Temp|Builds|Assets/Plugins)/')
TOOL = re.compile(r'((?:projects/[^/]+/)?tools/[^/]+)/.')
SCRIPT_SUFFIXES = ('.py', '.mjs', '.js', '.sh')
TEST_NAME = re.compile(r'(test_.*|.*_test|selftest.*)\.py|.*\.test\.m?js')
PROBLEMS = 'work/problems'
PROBLEM_NAME = re.compile(r'(\d{4}-\d{2}-\d{2})-[a-z0-9]+(-[a-z0-9]+)+\.md', re.ASCII)


def count_lines(text):
    return text.count('\n') + (1 if text and not text.endswith('\n') else 0)


def is_own_code(path):
    return path.endswith(CODE_SUFFIXES) and not path.endswith('.min.js') and not GENERATED.search(path)


def check_long_files(files, read):
    findings = []
    for path in files:
        if not is_own_code(path):
            continue
        lines = count_lines(read(path))
        if lines > LINE_LIMIT:
            action = 'split: %d lines at most (now %d)' % (LINE_LIMIT, lines)
            findings.append(Finding(Code.LONG_FILE, path, action))
    return findings


def is_script(path, read):
    return path.endswith(SCRIPT_SUFFIXES) or read(path).startswith('#!')


def check_untested_tools(files, read, absent=()):
    """absent: paths left out of a sparse copy; a test there still counts."""
    tested = {match.group(1) for match in map(TOOL.match, absent)
              if match and TEST_NAME.fullmatch(posixpath.basename(match.string))}
    tools = {}
    for path in files:
        match = TOOL.match(path)
        if match:
            tools.setdefault(match.group(1), []).append(path)
    findings = []
    for tool in sorted(tools):
        paths = tools[tool]
        if tool in tested or any(TEST_NAME.fullmatch(posixpath.basename(path)) for path in paths):
            continue
        if any(is_script(path, read) for path in paths):
            action = 'add a test: test_*.py, *_test.py, *.test.mjs, *.test.js or selftest*.py'
            findings.append(Finding(Code.UNTESTED_TOOL, tool, action))
    return findings


def is_problem_name(name):
    match = PROBLEM_NAME.fullmatch(name)
    if not match:
        return False
    try:
        date.fromisoformat(match.group(1))
    except ValueError:
        return False
    return True


def check_problem_files(files, read):
    findings = []
    for path in files:
        folder, name = posixpath.split(path)
        if folder != PROBLEMS or not name.endswith('.md') or name in ('CLAUDE.md', 'README.md'):
            continue
        if not is_problem_name(name):
            action = 'rename: `<YYYY-MM-DD>-<role>-<short>.md`, role and tail of [a-z0-9-]'
            findings.append(Finding(Code.PROBLEM_FILE, path, action))
        if speech and not speech.local().protection.search(read(path)):
            action = 'add a line `**Protection:** <what will keep it from happening again>`'
            findings.append(Finding(Code.PROBLEM_FILE, path, action))
    return findings
