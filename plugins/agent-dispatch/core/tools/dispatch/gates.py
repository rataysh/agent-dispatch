"""Merge gates that need the branch itself: independent validation (`validate: true`), secrets in commits and the repository's hygiene."""
from __future__ import annotations

import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import places  # noqa: E402
import secret_search  # noqa: E402
import workshop  # noqa: E402
from policy import Refused  # noqa: E402

CHECK = "tools/repo-hygiene"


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
    done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=wt, capture_output=True, timeout=300)
    if done.returncode != 0:
        raise Refused(f"cannot read the branch's commits: {done.stderr.decode(errors='replace').strip()[:200]}")
    return done.stdout.decode(errors="replace")


def require_no_secrets(wt, base: str) -> None:
    """A secret in any commit of the branch, even one the next commit removes: push sends them all. The secret-guard hook does not see what Bash writes."""
    span = f"{base}..HEAD"
    names = git_text(wt, "log", "--format=", "--name-only", "--diff-filter=ACR", "-M", "-z", span)
    found = [f"{n} — a file with keys" for n in dict.fromkeys(x.strip("\n") for x in names.split("\0")) if secret_search.KEY_FILES.search(n)]
    allow, name, inside, seen = secret_search.allowed(), "", False, set()
    diff = git_text(wt, "log", "-p", "--format=", "-U0", "-M", "--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", span)
    for line in diff.split("\n"):
        if line.startswith("diff --git "):
            inside = False
        elif line.startswith("@@"):
            inside = True
        elif not inside and line.startswith("+++ "):
            name = line[4:].removeprefix("b/").rstrip("\t")
        elif inside and line.startswith("+") and (what := secret_search.finds(line[1:], allow)):
            said = f"{name} — {what[0].partition(': ')[2]}"
            if said not in seen:
                seen.add(said)
                found.append(said)
    if found:
        more = f" and {len(found) - 5} more" if len(found) > 5 else ""
        raise Refused(f"the branch's commits hold what looks like a secret: {'; '.join(found[:5])}{more}. Remove it from the commits themselves "
                      "(one more does not help), revoke a key already sent. Not a secret — needs_owner: the dispatcher merges with --outside \"<why>\"")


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
