"""Repository hygiene checks: pure functions over a file list and a text reader."""
from dataclasses import dataclass
from enum import Enum
import fnmatch
from pathlib import Path
import posixpath
import re
import sys
from urllib.parse import unquote

sys.path.append(str(Path(__file__).resolve().parents[1] / 'dispatch'))
try:
    import speech  # the words of the workshop's languages
except ImportError:  # `dispatch merge` of an older version unpacks this check without tools/dispatch
    speech = None


class Code(Enum):
    MAP = 'map'
    MODULE_DESC = 'module-desc'
    REF_NAME = 'ref-name'
    BROKEN_LINK = 'broken-link'
    STALE_PHRASE = 'stale-phrase'
    STACK_JUNK = 'stack-junk'
    OLD_EPIC = 'old-epic'
    MODULE_TOUCHED = 'module-touched'
    LONG_FILE = 'long-file'
    UNTESTED_TOOL = 'untested-tool'
    PROBLEM_FILE = 'problem-file'


NOTICE_CODES = {Code.MODULE_TOUCHED}
MODULE_LINE_LIMIT = 40
REF_BAD_WORDS = re.compile(r'proposal|candidate|attempt|variant|retry', re.IGNORECASE)
EPIC_FOLDER = re.compile(r'^(work/\d{4}-\d{2}-\d{2}-[^/]+)/')
LINK = re.compile(r'\[[^\]]*\]\(\s*(<[^>]*>|[^)\s]+)(?:\s+"[^"]*")?\s*\)')
FENCE = re.compile(r'^\s*(```|~~~)')
INLINE_CODE = re.compile(r'`[^`]*`')
SCHEME = re.compile(r'^[a-zA-Z][a-zA-Z0-9+.-]*:')
MODULE_HEADER = re.compile(r'^#\s+(\S+)\s+—\s+\S')


@dataclass(frozen=True)
class Finding:
    code: Code
    path: str
    action: str


def module_docs(files):
    """Nested CLAUDE.md files (not the root one), sorted by path."""
    return sorted(f for f in files if f.endswith('/CLAUDE.md'))


def module_dir(doc_path):
    return posixpath.dirname(doc_path)


def check_module_desc(files, read):
    findings = []
    for doc in module_docs(files):
        lines = read(doc).splitlines()
        folder = module_dir(doc)
        if len(lines) > MODULE_LINE_LIMIT:
            action = 'shorten to %d lines (now %d)' % (MODULE_LINE_LIMIT, len(lines))
            findings.append(Finding(Code.MODULE_DESC, doc, action))
        match = MODULE_HEADER.match(lines[0]) if lines else None
        if not match or match.group(1).rstrip('/') != folder:
            action = 'first line: `# %s — <description>`' % folder
            findings.append(Finding(Code.MODULE_DESC, doc, action))
    return findings


def is_reference_path(path):
    if path.startswith('Design/References/'):
        return True
    return fnmatch.fnmatchcase(path, 'projects/*/Design/References/*')


def check_ref_names(files):
    findings = []
    for path in files:
        if is_reference_path(path) and REF_BAD_WORDS.search(posixpath.basename(path)):
            action = 'rename an accepted reference, move a candidate to Recordings/'
            findings.append(Finding(Code.REF_NAME, path, action))
    return findings


def is_work(path):
    return path.startswith('work/')


def markdown_lines(text):
    """Yield (line number, line) outside fenced code, with inline code removed."""
    in_fence = False
    for number, line in enumerate(text.splitlines(), 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            yield number, INLINE_CODE.sub('', line)


def link_target(raw):
    target = raw.strip('<>')
    if not target or target.startswith('#') or SCHEME.match(target):
        return None
    target = unquote(target.split('#', 1)[0].split('?', 1)[0])
    return target or None


def all_dirs(files):
    dirs = set()
    for path in files:
        parent = posixpath.dirname(path)
        while parent and parent not in dirs:
            dirs.add(parent)
            parent = posixpath.dirname(parent)
    return dirs


def resolve(md_path, target):
    if target.startswith('/'):
        joined = target.lstrip('/')
    else:
        joined = posixpath.join(posixpath.dirname(md_path), target)
    return posixpath.normpath(joined)


def link_exists(resolved, file_set, dirs):
    if resolved.startswith('..'):
        return False
    return resolved == '.' or resolved in file_set or resolved in dirs


def check_broken_links(files, read, absent=()):
    """absent: paths in git but left out of a sparse copy: valid targets, never read."""
    file_set = set(files) | set(absent)
    dirs = all_dirs(file_set)
    findings = []
    for path in files:
        if not path.endswith('.md') or is_work(path):
            continue
        for number, line in markdown_lines(read(path)):
            for match in LINK.finditer(line):
                target = link_target(match.group(1))
                if target is None:
                    continue
                if not link_exists(resolve(path, target), file_set, dirs):
                    where = '%s:%d' % (path, number)
                    action = 'fix or remove the link to `%s`' % target
                    findings.append(Finding(Code.BROKEN_LINK, where, action))
    return findings


def check_stale_phrases(files, read):
    findings = []
    if not speech:
        return findings
    stale = speech.local().stale
    for path in files:
        if not path.endswith('.md') or is_work(path):
            continue
        if path.startswith('tools/repo-hygiene/'):
            continue
        for number, line in enumerate(read(path).splitlines(), 1):
            for match in stale.finditer(line):
                where = '%s:%d' % (path, number)
                action = 'remove "%s": the law is the current documents of the project' % match.group()
                findings.append(Finding(Code.STALE_PHRASE, where, action))
    return findings


def check_stack_junk(files, junk):
    """junk: (glob inside a project, what to do) from stacks/<stack>/stack.json."""
    findings = []
    for path in files:
        for glob, why in junk:
            if fnmatch.fnmatchcase(path, glob) or fnmatch.fnmatchcase(path, '*/' + glob):
                findings.append(Finding(Code.STACK_JUNK, path, why))
    return findings


def check_epic_folders(files):
    """No epic folders: one may only come back with an old branch."""
    folders = sorted({match.group(1) for match in map(EPIC_FOLDER.match, files) if match})
    action = 'there are no epics any more: move what is needed to the project documents, delete the folder, history is in git'
    return [Finding(Code.OLD_EPIC, folder + '/', action) for folder in folders]


def module_of(path, module_dirs):
    parent = posixpath.dirname(path)
    while parent:
        if parent in module_dirs:
            return parent
        parent = posixpath.dirname(parent)
    return None


def check_module_touched(files, changed):
    module_dirs = {module_dir(doc) for doc in module_docs(files)}
    changed_set = set(changed)
    touched = {}
    for path in changed:
        module = module_of(path, module_dirs)
        if module and path != module + '/CLAUDE.md':
            touched.setdefault(module, path)
    findings = []
    for module in sorted(touched):
        doc = module + '/CLAUDE.md'
        if doc not in changed_set:
            action = 'files of the module changed (%s): check that its description is still true' % touched[module]
            findings.append(Finding(Code.MODULE_TOUCHED, doc, action))
    return findings


def parse_deferred(text):
    patterns = []
    for line in text.splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            patterns.append(line)
    return patterns


def is_deferred(finding, patterns):
    """Pattern is `<glob>` (any finding) or `<code>:<glob>` (only that code)."""
    path = finding.path.split(':', 1)[0]
    own_prefix = finding.code.value + ':'
    return any(fnmatch.fnmatchcase(path, pattern.removeprefix(own_prefix)) for pattern in patterns)


def split_findings(findings, patterns, notice_codes=NOTICE_CODES):
    """Return (errors, review): notices and deferred paths go to review."""
    errors = []
    review = []
    for finding in findings:
        if finding.code in notice_codes or is_deferred(finding, patterns):
            review.append(finding)
        else:
            errors.append(finding)
    return errors, review
