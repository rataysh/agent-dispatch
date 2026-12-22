"""What an agent is started with: the program, the model and the rights. One place for `dispatch start`.

Claude — a settings file with hooks (dispatch_core.build_settings). Codex and Antigravity — without full access and without
confirmation windows: Codex in its sandbox, Antigravity in auto mode with a sandbox and the hub's guards (.agents/hooks.json).
"""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

ROLES = ("lead", "worker", "research")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULTS = {"claude": ("opus", "medium"), "codex": ("gpt-6.3-astra", "low"),
            "antigravity": ("gemini-4-neon-high", None)}  # for Gemini the effort is part of the model name
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._\[\]-]*")
POINTER = "Your brief is in the file {}. Read it whole and do it."

NOTE = """
## Your program is {agent}, not Claude Code

- The rules do not load by themselves: read `{hub}CLAUDE.md`{root}{rules}. The working folder is {cwd}.
- You have none of the Claude Code skills, subagents and tools named in the rules: do the work yourself.
- Do not ask a question in a window and do not wait on the screen: write a `needs_owner` line in the status file, then end the turn. The answer comes here as a message.
- Rewrite the status file before the end of every turn: it shows that you have finished.
- {access}
"""
ACCESS = {
    "codex": "You are in a sandbox: commands have no network, you write only to your copy and the files named here. Do not bypass a refusal of the sandbox: put it in the report.",
    "antigravity": "Commands run in a sandbox: you write to your copy and the files named here; do not ask to run a command outside the sandbox — a window appears and you hang. Do not bypass a guard's refusal: put it in the report.",
}
NO_MERGE = " Commit to your branch; the dispatcher merges into `main`: when finished — `state: done`, `shipped: none`, do not call `dispatch merge`."


def choose(agent: str, model: str | None, effort: str | None) -> tuple[str, str | None]:
    """Model and effort: the named ones or the program's usual ones. Anything unclear — ValueError."""
    if agent not in DEFAULTS:
        raise ValueError(f"--agent {agent}: only {', '.join(DEFAULTS)}")
    if model and not MODEL.fullmatch(model):
        raise ValueError(f"--model {model}: a model identifier is needed")
    if effort and effort not in EFFORTS:
        raise ValueError(f"--effort {effort}: only {', '.join(EFFORTS)}")
    usual_model, usual_effort = DEFAULTS[agent]
    return model or usual_model, effort or usual_effort


def brief_note(run: dict) -> str:
    agent = run.get("agent", "claude")
    if agent == "claude":
        return ""
    rules = f" and `{run['where']}/CLAUDE.md`" if run.get("repo") else "" if run["project"] == "hub" else f" and `projects/{run['project']}/CLAUDE.md`"
    inside = run.get("cwd")
    if run.get("plain"):
        rules = f" and `{run['worktree']}/projects/{run['project']}/CLAUDE.md`, if they are there"
    return NOTE.format(agent=agent, rules=rules, hub=f"{run['worktree']}/" if inside else "", root="" if inside else " in the root of the copy",
                       cwd=f"`{inside}`" if inside else "the root of the copy",
                       access=ACCESS[agent] + ("" if run["role"] == "research" else NO_MERGE))


REPO_NOTE = """
## The project lives in another repository

- The working folder is {cwd}; the project's repository `{name}` is inside the workshop's copy `{worktree}`: `{copy}`, the project's folder is `{where}`.
- First read `CLAUDE.md` in the root of that repository and in the project's folder, and `{where}/PROJECT.md`: they add to the workshop's rules and do not weaken them. The stack's rules come by themselves.
- Change and commit only in `{copy}` (`git -C {copy} …`), on branch `{branch}`. The workshop's own files and the other folders in `repos/` are read-only.
- Only `dispatch merge` merges into `main`; `git push` — only your own branch: `git -C {copy} push origin HEAD:{branch}`.
- `checks` run in the project's folder. The workshop's tools are in `$UML_HUB/tools/…`.
"""


GUEST_NOTE = """
## The project lives in someone else's work repository, you are a guest in it

- The working folder is {cwd}; repository `{name}` is inside the workshop's copy `{worktree}`: `{copy}`, the project's folder is `{where}`. The project's card and notes are in the workshop: `{notes}/`, read-only.
- The rules of that repository come before the workshop's habits: read its `CLAUDE.md`, `CONTRIBUTING`, the rules of branches and commits. Language, form of commit messages, signatures and git hooks are its own; in text for it do not mention the workshop, the run or the owner.
- Add nothing of your own: no `CLAUDE.md`, no `PROJECT.md`, no notes, settings or journals — only what the task is about.
- Commit only in `{copy}` (`git -C {copy} …`), on branch `{branch}`. `dispatch merge` sends it: the checks and a push to `{remote}`; a person merges it into `{trunk}` with a pull request. Everywhere in the brief "merge into main" means this. `shipped:` is the branch's commit. Remarks from the pull request are new commits and `dispatch merge` again; what was sent is not rewritten.
- The code, its pieces, logs and names from it go nowhere but its own `origin`: no pages, no gists, no outside sites or models; in a search — only general questions.
"""


PLAIN_NOTE = """
## The project is an ordinary folder without a git server

- The working folder is the project itself, `{path}`: you change the person's real files, there is no separate copy. Write only inside it; read freely.
- Rules: `{worktree}/CLAUDE.md`; the project's card and notes: `{worktree}/projects/{project}/`, read-only.
- A snapshot was taken before you started: `dispatch undo {run}` brings the folder back. Make no backup copies of your own, no `git init`, no commits.
- Nothing is merged into a branch. Finished — `"$UML_HUB/tools/dispatch/dispatch" merge`: it runs `checks` from the card and records the work as accepted; then `state: done`, `shipped: none`, `nothing_to_ship: the work is in the folder`.
- Journal of problems: `$UML_STATE/problems/`. Helpers are only subagents of this chat: one agent works in the folder at a time.
"""


def repo_note(run: dict) -> str:
    if run.get("plain"):
        return PLAIN_NOTE.format(path=run["cwd"], worktree=run["worktree"], project=run["project"], run=run["run_id"])
    if not run.get("repo"):
        return ""
    cwd = f"`{run['cwd']}`" if run.get("cwd") else "the root of the workshop's copy"
    copy = Path(run["repo_copy"]).relative_to(run["worktree"]).as_posix()
    if run.get("guest"):
        return GUEST_NOTE.format(cwd=cwd, worktree=run["worktree"], name=run["repo"]["name"], copy=copy, where=run["where"], branch=run["branch"],
                                 notes=run["notes"], remote=run["remote_branch"], trunk=run["trunk"])
    return REPO_NOTE.format(cwd=cwd, worktree=run["worktree"], name=run["repo"]["name"], copy=copy, where=run["where"], branch=run["branch"])


def own_files(run: dict) -> list[str]:
    """Files outside the copy that the agent writes itself."""
    out = [run["status_file"]]
    if run["role"] == "research":
        return out + [run["report"]]
    return out + [str(Path(run["status_file"]).parent.parent / "plans" / f"{run['run_id']}.md")]


def git_store(run: dict) -> tuple[Path, Path] | None:
    """(the git folder of this copy, the shared .git) or None for the main copy."""
    link = Path(run.get("repo_copy") or run["worktree"]) / ".git"
    if not link.is_file():
        return None
    own = Path(link.read_text().removeprefix("gitdir:").strip())
    return own, own.parent.parent


def git_dirs(run: dict) -> list[str]:
    """Where `git commit` writes in a separate copy: its index, objects and the wt/ branches. Git hooks and settings are closed."""
    store = git_store(run)
    if run["role"] == "research" or run.get("plain") or not store:  # the main copy: we do not open the whole .git
        return []
    own, common = store
    return [str(own), *(str(common / d) for d in ("objects", "refs/heads/wt", "logs/refs/heads/wt"))]


def antigravity_settings(run: dict) -> dict:
    """Settings for one run (`agy --settings`): the owner's saved settings do not change."""
    allow = [f"write_file({p})" for p in (*own_files(run), *git_dirs(run))]
    # .git is the only thing auto mode asks about in a window when reading; without it even git log does not work
    store = git_store(run)
    reads = [run["brief"], Path(run["worktree"]) / ".git", *([Path(run["repo_copy"]) / ".git"] if run.get("repo") else []), *([store[1]] if store else [])]
    allow += [*(f"read_file({p})" for p in reads), "read_url(*)"]
    if run["role"] != "research":
        allow += ["command(git add)", "command(git commit)"]
    return {"agentMode": "auto", "enableTerminalSandbox": True, "trustedWorkspaces": [run["worktree"], *([run["cwd"]] if run.get("cwd") else [])],
            # a ban refuses the agent at once; without it a risky command hangs the agent with a window
            "permissions": {"allow": allow, "deny": ["command(git push)", "command(sudo)"]}}


def argv(run: dict, settings: Path) -> list[str]:
    """The program's command. There is no full access and no skipping of trust here, and there must not be."""
    agent, model, effort = run.get("agent", "claude"), run["model"], run.get("effort")
    pointer = POINTER.format(run["brief"])
    if agent == "claude":
        # no --permission-mode bypassPermissions and no --add-dir: both show a confirmation screen, the agent hangs
        return ["claude", "--settings", str(settings), "--model", model, "--effort", effort, pointer]
    if agent == "codex":
        roots = json.dumps([*own_files(run), *git_dirs(run)], ensure_ascii=False)
        # --no-daemon: Codex's shared server does not see this run's UML_*; -a never: a refusal instead of a window
        return ["codex", "--no-daemon", "--model", model, "-c", f'model_reasoning_effort="{effort}"',
                "--sandbox", "workspace-write", "--ask-for-approval", "never",
                "--no-alt-screen",  # agent-term keeps past lines only of the plain view
                "-c", f"sandbox_workspace_write.writable_roots={roots}",
                *(["--search"] if run["role"] == "research" else []), pointer]
    own = settings.parent / f"{run['run_id']}-antigravity.json"
    own.write_text(json.dumps(antigravity_settings(run), ensure_ascii=False, indent=2) + "\n")
    # --no-server: Antigravity's shared server does not see UML_*, and the hub's guards would be silent
    return ["agy", "--no-server", "--settings", str(own), "--model", model, *(["--effort", effort] if effort else []),
            "--prompt-interactive", pointer]


def command(run: dict, settings: Path) -> str:
    """The line for the terminal: the folder, the UML_* variables, the program."""
    state = Path(run["status_file"]).parent.parent  # the agent's hooks read the same state as the dispatcher
    env = {"UML_STATE": str(state), "UML_RUN": run["run_id"], "UML_ROLE": run["role"], "UML_STATUS": run["status_file"],
           "UML_BRIEF": run["brief"], "UML_HUB": run["worktree"], "UML_PROJECT": run["project"],
           "UML_SCOPE": ",".join(run["scope_paths"])}
    if run.get("report"):
        env["UML_REPORT"] = run["report"]
    if run.get("repo"):
        env["UML_REPO"] = run["repo_copy"]  # for the guards: commit and push only here
    if run.get("guest"):
        env["UML_BRANCH"] = run["remote_branch"]  # a guest: only dispatch merge sends, after the checks
    if run.get("plain"):
        env["UML_PLAIN"] = run["cwd"]
    env.update({k: os.environ[k] for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME") if os.environ.get(k)})  # the terminal starts from a clean environment
    cd = f"cd {shlex.quote(run['cwd'])} && " if run.get("cwd") else ""
    if run.get("agent", "claude") != "claude":
        env["UML_SETTINGS"] = str(settings)  # the list of guards for the Antigravity adapter
    elif cd:
        pass
    elif run["project"] != "hub" and not run.get("repo"):
        cd = f"cd {shlex.quote('projects/' + run['project'])} && "
    envs = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    return f"{cd}{envs} {shlex.join(argv(run, settings))}"
