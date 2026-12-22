"""Module map: CLAUDE.md keeps one line, the table of nested CLAUDE.md is printed on demand."""
import re

from checks import Code, Finding, module_dir, module_docs

MAP_LINE = re.compile(r'^\*\*[^\W\d_]+:\*\* \[[^\]]+\]\([^)\s]+\)', re.MULTILINE)  # **Map:** [tools](tools/README.md); the word may be in any language
EXAMPLE = '**Map:** [tools](tools/README.md) · …'
OLD_MARKER = '<!-- repo-map:'
SEPARATOR = ' — '


def description(text):
    lines = text.splitlines()
    first = lines[0] if lines else ''
    if SEPARATOR in first:
        return first.split(SEPARATOR, 1)[1].strip()
    return first.lstrip('#').strip()


def build_table(files, read):
    """Table of every nested CLAUDE.md (top level and projects/*), for `check.py map`."""
    rows = ['| Module | What is here |', '| --- | --- |']
    for doc in module_docs(files):
        folder = module_dir(doc)
        cell = description(read(doc)).replace('|', '\\|')
        rows.append('| [%s/](%s/CLAUDE.md) | %s |' % (folder, folder, cell))
    return '\n'.join(rows)


def check_map(rules_text):
    """CLAUDE.md has the one-line map and no old generated table."""
    if rules_text is None:
        return [Finding(Code.MAP, 'CLAUDE.md', 'no such file')]
    if OLD_MARKER in rules_text:
        return [Finding(Code.MAP, 'CLAUDE.md', 'remove the table of modules between the repo-map markers: '
                        'the map is one line `%s`' % EXAMPLE)]
    if not MAP_LINE.search(rules_text):
        return [Finding(Code.MAP, 'CLAUDE.md', 'put the map line back: `%s`' % EXAMPLE)]
    return []
