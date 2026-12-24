"""Merge gates that need the branch itself: independent validation (`validate: true`), secrets in commits and the repository's hygiene."""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import places  # noqa: E402
import repos  # noqa: E402
import secret_search  # noqa: E402
import workshop  # noqa: E402
from policy import Refused  # noqa: E402

CHECK = "tools/repo-hygiene"
OLDEST_GIT = (2, 41)


def patch_id(sh, wt, base: str, tip: str) -> str:
    """A fingerprint of the changes base...tip: a rebase without conflicts does not change it."""
    code, out, _ = sh.run(["/bin/sh", "-c", 'git diff "$1...$2" | git patch-id --stable', "sh", base, tip], cwd=wt)
    return out.split(" ")[0] if code == 0 else ""


def validation_file(state: Path, run_id: str) -> Path:
    return state / "validation" / f"{run_id}.md"


def require_validation(sh, card: dict, state: Path, run_id: str, wt, trunk: str = places.MAIN) -> None:
    if card.get("validate") is not True:
        return
    path = validation_file(state, run_id)
    how = (f"run the validator agent of the stack or a fresh general-purpose subagent (model opus) that did not write the code; it writes {path}: "
           "a line `commit: <HEAD>`, the last line `PASS`")
    if not path.is_file():
        raise Refused(f"the project is strict (validate: true) and there is no independent validation — {how}")
    lines = [x.strip().strip("`*") for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not lines or lines[-1] != "PASS":
        raise Refused(f"independent validation did not pass: {(lines or ['empty'])[-1][:200]}")
    m = next((m for x in lines if (m := re.match(r"commit:\s*`?([0-9a-f]{7,40})", x, re.I))), None)
    want = patch_id(sh, wt, trunk, "HEAD")
    if not m or not want or patch_id(sh, wt, trunk, m.group(1)) != want:
        raise Refused(f"independent validation is not about these changes (the branch is different since then): {how}")


def git_text(wt, *args: str) -> str:
    empty = subprocess.run(["git", "hash-object", "-t", "tree", "/dev/null"], cwd=wt, capture_output=True, text=True, timeout=30).stdout.strip()
    # GIT_ATTR_SOURCE: a branch's own .gitattributes ("*.json -diff") must not turn text into "Binary files differ"; git before 2.41 does not know it
    done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=wt, capture_output=True, timeout=300, env={**os.environ, "GIT_ATTR_SOURCE": empty})
    if done.returncode != 0:
        raise Refused(f"cannot read the branch's commits: {repos.hide(done.stderr.decode(errors='replace').strip())[:200]}")
    return done.stdout.decode(errors="replace")


def code_of(place: str, kind: str, value: str) -> str:
    """The name of one finding: the same value in another file, or another value in the same one, has another code."""
    return hashlib.sha256("\0".join((place, kind, value)).encode(errors="surrogateescape")).hexdigest()[:10]


def added_lines(patch: str):
    """(file, line) of every line a commit adds; of a merge commit — what none of its parents has, so a resolved conflict is read too."""
    name, parents = "", 0
    for line in patch.split("\n"):
        if line.startswith("diff --"):
            parents = 0
        elif line.startswith("@@"):
            parents = len(line) - len(line.lstrip("@")) - 1
        elif not parents and line.startswith("+++ "):
            name = line[4:].removeprefix("b/").rstrip("\t")
        elif parents and line.startswith("+" * parents):
            yield name, line[parents:]


def secrets_in(wt, base: str, allow: list[re.Pattern]) -> dict[str, str]:
    """{code: what it is}: files with keys, lines and messages of every commit of the branch. A binary file is judged by its name only."""
    span, found = f"{base}..HEAD", {}
    names = git_text(wt, "log", "-c", "--format=", "--name-only", "--diff-filter=ACR", "-M", "-z", span)
    for name in dict.fromkeys(x.strip("\n") for x in names.split("\0")):
        if secret_search.KEY_FILES.search(name):
            found[code_of(name, "file", "")] = f"{name} — a file with keys"

    def look(place: str, line: str) -> None:
        if not any(a.search(line) for a in allow):
            for kind, value in secret_search.in_line(line):
                found[code_of(place, kind, value)] = f"{place} — {kind} ({value[:4]}…)"

    patch = git_text(wt, "log", "-p", "-c", "--format=", "-U0", "-M", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", span)
    for name, line in added_lines(patch):
        look(name, line)
    for line in git_text(wt, "log", "--format=%an%n%ae%n%cn%n%ce%n%B", span).split("\n"):
        look("the message of a commit", line)
    return found


def allowed_in_main(hub) -> list[re.Pattern]:
    """The workshop's own exceptions, as main has them: a branch does not excuse itself."""
    path = secret_search.ALLOW.relative_to(secret_search.ALLOW.parents[2]).as_posix()
    if not git_text(hub, "ls-tree", "--name-only", "--full-tree", places.MAIN, "--", path).strip():
        return []
    return secret_search.patterns(git_text(hub, "show", f"{places.MAIN}:{path}"))


def require_no_secrets(wt, base: str, hub=None, not_secret: dict[str, str] | None = None) -> None:
    """A secret in any commit of the branch, even one the next commit removes: push sends them all. The secret-guard hook does not see what Bash writes.

    hub — the workshop's copy when wt is another repository. not_secret — {code: why}: the findings somebody has looked at, one by one; nothing else skips this."""
    found = {code: what for code, what in secrets_in(wt, base, allowed_in_main(hub or wt)).items() if code not in (not_secret or {})}
    if found:
        more = f" and {len(found) - 5} more" if len(found) > 5 else ""
        raise Refused(f"the branch's commits hold what looks like a secret: {'; '.join(f'{what} [{code}]' for code, what in list(found.items())[:5])}{more}. "
                      "Remove it from the commits themselves (one more does not help), revoke a key already sent. Not a secret — needs_owner: what the value is; "
                      "the dispatcher merges with --not-secret <code> \"<why>\", for each finding apart")


def old_git(said: str) -> str:
    """The search for secrets relies on GIT_ATTR_SOURCE (see secrets): an older git ignores it in silence, and a branch could hide a key."""
    number = re.match(r"git version (\d+)\.(\d+)", said)
    if not number or (int(number[1]), int(number[2])) < OLDEST_GIT:
        return (f"git {'.'.join(map(str, OLDEST_GIT))} or newer is needed, here it is \"{said[:60] or 'not known'}\": an older one does not see everything in the search for keys. Update git and repeat")
    return ""


def require_git(sh, wt) -> None:
    if why := old_git(sh.git(wt, "--version")[1].strip()):
        raise Refused(why)


def require_hygiene(sh, wt, hub=None, trunk: str = places.MAIN, project_repo: bool = False) -> None:
    """The check is from the workshop's origin/main, not from the agent's folder: a branch does not change what checks it. hub — the workshop's copy when wt is another repository."""
    with tempfile.TemporaryDirectory() as tmp:
        if unpack(sh, hub or wt, Path(tmp)):
            run_hygiene(sh, wt, Path(tmp), trunk, "--root", str(wt), *(["--project-repo"] if project_repo else []))


def unpack(sh, hub, to: Path) -> bool:
    """Unpack the workshop's repo-hygiene; False — it has no such check."""
    code, text, _ = sh.git(hub, "show", f"{places.MAIN}:{workshop.FILE}")
    words = workshop.parse(text).get("words", []) if code == 0 else []  # the check knows the languages of the workshop
    code, out, err = sh.git(hub, "ls-tree", "--name-only", "--full-tree", places.MAIN, "--", CHECK, "tools/stack", "stacks", "tools/dispatch",
                            workshop.FILE, *words)
    if code == 0 and CHECK not in out.split("\n"):
        return False
    if code == 0:
        code, _, err = sh.git(hub, "archive", "-o", str(to / "x.tar"), places.MAIN, "--", *out.split())
    if code != 0:
        raise Refused(f"cannot read {CHECK} of the workshop: {err.strip()[:200]}")
    with tarfile.open(to / "x.tar") as tar:
        tar.extractall(to, filter="data")
    return True


def run_hygiene(sh, wt, tools: Path, trunk: str, *more: str) -> None:
    script = tools / CHECK / "check.py"
    if not script.is_file():
        return
    code, out, err = sh.run([sys.executable, "-B", str(script), "--base", trunk, "--merge", *more], cwd=wt, timeout=300)
    if code != 0:
        raise Refused("repo-hygiene found errors:\n" + "\n".join((out + err).strip().splitlines()[:20]))
