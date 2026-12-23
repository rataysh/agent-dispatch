"""Ignored files of a copy that exist nowhere else (recordings, clips, databases, shots): found, then saved.

Skipped: shots of checks (CHECKS), what one command makes again (REMADE, caches named by stacks/<stack>/stack.json), links, and files with the same content at the same
path of the main checkout. Everything unknown counts as valuable. A file of keys (.env, *.pem) is not carried around: the copy stays until a person decides.
"""
import filecmp
import os
from pathlib import Path
import shutil
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'stack'), str(Path(__file__).resolve().parents[1] / 'dispatch')]
from secret_search import KEY_FILES  # noqa: E402
import traits  # noqa: E402

CHECKS = ('recordings', 'check')  # shots and builds an agent made only to check its work: `Recordings/check/` at the root of a copy, thrown away with it
REMADE = {'node_modules', '__pycache__', 'dev-build', '.wrangler', '.DS_Store'}


class Doubt(Exception):
    """Cannot tell what is inside: the copy stays."""


def remade(path, stacks=()):
    return path.name in REMADE or path.suffix == '.pyc' or any(
        path.name == s.get('note', {}).get('file') or (path.name in s['cache'] and (path.parent / s['marker']).is_dir())
        for s in stacks)


def fail(error):
    raise error


def files_under(path, stacks=()):
    if path.is_symlink() or remade(path, stacks):
        return
    if not path.is_dir():
        yield path
        return
    for folder, names, files in os.walk(path, onerror=fail):
        folder = Path(folder)
        if '.git' in names or '.git' in files:
            raise Doubt(f'another repository inside: {folder.name}')
        names[:] = [n for n in names if not (folder / n).is_symlink() and not remade(folder / n, stacks)]
        yield from (folder / f for f in files if not (folder / f).is_symlink() and not remade(folder / f, stacks))


def same(one, two):
    return two.is_file() and filecmp.cmp(one, two, shallow=False)


def find(copy, main, ignored, hub=None):
    """Paths relative to the copy; ignored — entries of `git status --ignored`; hub — whose stacks/ say what is cache (default: main)."""
    try:
        stacks = traits.on_disk(hub or main)
    except traits.Damaged as error:
        raise Doubt(str(error))
    found = []
    for entry in ignored:
        for path in files_under(copy / entry.rstrip('/'), stacks):
            rel = path.relative_to(copy)
            if not same(path, main / rel):
                if KEY_FILES.search(rel.as_posix()) and 'site-packages' not in rel.parts:
                    raise Doubt(f'a file of keys that is nowhere else: {rel} — take it or delete it yourself')
                if tuple(p.lower() for p in rel.parts[:2]) == CHECKS and len(rel.parts) > 2:
                    continue
                found.append(rel)
    return found


def save(copy, files, dest):
    """Copy the files to dest and compare every byte; an error leaves the copy alone."""
    for rel in files:
        target = dest / rel
        if target.exists():
            if same(copy / rel, target):
                continue
            raise Doubt(f'another file is already saved: {target}')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(copy / rel, target)
        if not same(copy / rel, target):
            raise Doubt(f'the file was saved with an error: {rel}')
