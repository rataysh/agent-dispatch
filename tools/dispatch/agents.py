"""What an agent is started with: the program, the model and the rights. One place for `dispatch start`.

Claude — a settings file with hooks (dispatch_core.build_settings). Codex and Antigravity — without full access and without
confirmation windows: Codex in its sandbox, Antigravity in auto mode with a sandbox and the hub's guards (.agents/hooks.json).
A researcher of Antigravity is not in auto mode: that mode itself lets commands it finds harmless out of the sandbox.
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

- The rules do not load by themselves: read `{hub}CLAUDE.md`{root}{rules}; a file that is not there has no rules for you. The working folder is {cwd}.
- You have none of the Claude Code skills, subagents and tools named in the rules: do the work yourself.
- Do not ask a question in a window and do not wait on the screen: write a `needs_owner` line in the status file, then end the turn. The answer comes here as a message.
- Rewrite the status file before the end of every turn: it shows that you have finished.
- {access}
"""
ACCESS = {
    "codex": "You are in a sandbox: commands have no network, you write only to your copy and the files named here. Do not bypass a refusal of the sandbox: put it in the report.",
    "antigravity": "Commands run in a sandbox: you write to your copy and the files named here; do not ask to run a command outside the sandbox — a window appears and you hang. Do not bypass a guard's refusal: put it in the report.",
}
READER = ("You only read: the guards let you write the report and the status and nothing else. Commands run in a sandbox without network, a request to leave it is refused; "
          "pages — only with your web tools. Subagents, MCP servers and questions in a window are refused too. Do not bypass a refusal: put it in the report.")
IN_FOLDER = "You are in a sandbox: commands have no network, you write only to the folder and the files named here. Do not bypass a refusal of the sandbox: put it in the report."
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
        rules = f" and `{run['worktree']}/projects/{run['project']}/CLAUDE.md`"
    access = READER if agent == "antigravity" and run["role"] == "research" else IN_FOLDER if run.get("plain") else ACCESS[agent]
    return NOTE.format(agent=agent, rules=rules, hub=f"{run['worktree']}/" if inside else "", root="" if inside else " in the root of the copy",
                       cwd=f"`{inside}`" if inside else "the root of the copy",
                       access=access + ("" if run["role"] == "research" or run.get("plain") else NO_MERGE))


REPO_NOTE = """
## The project lives in another repository

- The working folder is {cwd}; the project's repository `{name}` is inside the workshop's copy `{worktree}`: `{copy}`, the project's folder is `{where}`.
- First read `CLAUDE.md` in the root of that repository and in the project's folder, if they are there, and `{where}/PROJECT.md`: they add to the workshop's rules and do not weaken them. The stack's rules come by themselves.
- Change and commit only in `{copy}` (`git -C {copy} …`), on branch `{branch}`. The workshop's own files and the other folders in `repos/` are read-only.
- Only `dispatch merge` sends anything to the server: first the search for secrets and the checks, then `main`. Do not push, your own branch neither; helpers take it from the local repository. It answers that the person's folder is NOT updated — put that and the reason into the report.
- `checks` run in the project's folder. The workshop's tools are in `$UML_HUB/tools/…`.
"""


GUEST_NOTE = """
## The project lives in someone else's work repository, you are a guest in it

- The working folder is {cwd}; repository `{name}` is inside the workshop's copy `{worktree}`: `{copy}`, the project's folder is `{where}`. The project's card and notes are in the workshop: `{notes}/`, read-only.
- The rules of that repository come before the workshop's habits: read, if they are there, its `CLAUDE.md`, `CONTRIBUTING`, the rules of branches and commits. Language, form of commit messages, signatures and git hooks are its own; in text for it do not mention the workshop, the run or the owner.
- Add nothing of your own: no `CLAUDE.md`, no `PROJECT.md`, no notes, settings or journals — only what the task is about.
- Commit only in `{copy}` (`git -C {copy} …`), on branch `{branch}`. `dispatch merge` sends it: the checks and a push to `{remote}`; a person merges it into `{trunk}` with a pull request. Everywhere in the brief "merge into main" means this. `shipped:` is the branch's commit. Remarks from the pull request are new commits and `dispatch merge` again; what was sent is not rewritten.
- The code, its pieces, logs and names from it go nowhere but its own `origin`: no pages, no gists, no outside sites or models; in a search — only general questions.
"""


PLAIN_NOTE = """
## The project is an ordinary folder without a git server

- The working folder is the project itself, `{path}`: you change the person's real files, there is no separate copy. Write only inside it; read freely.
- Rules: `{worktree}/CLAUDE.md`; the project's card and notes: `{worktree}/projects/{project}/`, if they are there, read-only.
- A snapshot was taken before you started: `dispatch undo {run}` brings the folder back. Make no backup copies of your own, no `git init`, no commits; do not push, whatever remotes it has.
{end}
"""
PLAIN_END = """- Nothing is merged into a branch. Finished — `"$UML_HUB/tools/dispatch/dispatch" merge`: it runs `checks` from the card and records the work as accepted; then `state: done`, `shipped: none`, `nothing_to_ship: the work is in the folder`.
- Journal of problems: `$UML_STATE/problems/`. Helpers are only subagents of this chat: one agent works in the folder at a time."""
# Codex cannot write the state of the run from its sandbox: the dispatcher accepts. nothing_to_ship would tell it that there is nothing to accept
PLAIN_END_OTHERS = """- This section is stronger than what the brief says about branches, commits, `dispatch merge` and the place for problems: here you do not commit and do not merge. Finished — run the `checks` of the card yourself, then `state: done`, `shipped: none`, without a line `nothing_to_ship`: the dispatcher runs the checks and accepts the work.
- Problems go into your last message. You work alone: one agent works in the folder at a time."""


COPY_NOTE = """
## The project is an ordinary folder, you read a copy of it

- The project: `{at}`, an exact copy of `{of}` made when you started, its git history included. Read here, not there: the original may be changing.
- The copy is yours alone and is thrown away after your report. Rules: `{worktree}/CLAUDE.md`; the project's card and notes: `{worktree}/projects/{project}/`, if they are there.
- Your opinion is independent: do not look for reports, briefs and statuses of other agents.
"""


# A researcher sends nothing: the notes above tell of branches, commits and merging, and it would get two opposite orders
READ_REPO = """
## The project lives in another repository, you only read it

- The working folder is {cwd}; the project's repository `{name}` is inside the workshop's copy `{worktree}`: `{copy}`, the project's folder is `{where}`, its git history included. The card: `{card}`.
- Rules, if they are there: `CLAUDE.md` in the root of that repository and in the project's folder. They add to the workshop's rules.
- Change nothing in either repository: your report and status lie outside of them.
- Your opinion is independent: do not look for reports, briefs and statuses of other agents.
"""
READ_GUEST = """- It is someone else's work repository. The code, its pieces, logs and names from it go nowhere: no pages, no gists, no outside sites or models; in a search — only general questions.
"""
READ_PLAIN = """
## The project is an ordinary folder, you only read it

- The working folder is the project itself, `{path}`: these are the person's real files, change nothing in it.
- Rules: `{worktree}/CLAUDE.md`; the project's card and notes: `{worktree}/projects/{project}/`, if they are there.
- Your opinion is independent: do not look for reports, briefs and statuses of other agents.
"""


def read_note(run: dict) -> str:
    if run.get("plain"):
        return READ_PLAIN.format(path=run["cwd"], worktree=run["worktree"], project=run["project"])
    if not run.get("repo"):
        return ""
    guest = run.get("guest")
    return READ_REPO.format(cwd=f"`{run['cwd']}`" if run.get("cwd") else "the root of the workshop's copy", worktree=run["worktree"], name=run["repo"]["name"],
                            copy=Path(run["repo_copy"]).relative_to(run["worktree"]).as_posix(), where=run["where"],
                            card=f"{run['notes'] if guest else run['where']}/PROJECT.md") + (READ_GUEST if guest else "")


def repo_note(run: dict) -> str:
    if run.get("disposable"):
        return COPY_NOTE.format(**run["disposable"], worktree=run["worktree"], project=run["project"])
    if run["role"] == "research":
        return read_note(run)
    if run.get("plain"):
        return PLAIN_NOTE.format(path=run["cwd"], worktree=run["worktree"], project=run["project"], run=run["run_id"],
                                 end=PLAIN_END if run.get("agent", "claude") == "claude" else PLAIN_END_OTHERS)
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
    own = Path(os.path.normpath(link.parent / link.read_text().removeprefix("gitdir:").strip()))  # git 2.48+ may write it relative
    return own, own.parent.parent


def git_dirs(run: dict) -> list[str]:
    """Where `git commit` writes in a separate copy: its index, objects and the wt/ branches. Git hooks and settings are closed."""
    store = git_store(run)
    if run["role"] == "research" or run.get("plain") or not store:  # the main copy: we do not open the whole .git
        return []
    own, common = store
    return [str(own), *(str(common / d) for d in ("objects", "refs/heads/wt", "logs/refs/heads/wt"))]


def readable(run: dict) -> list[str]:
    """What a researcher of Antigravity may read: its copy with the git data of the project, its brief, its own files. Not the state folder: other agents' reports are there."""
    store = git_store(run) if not run.get("disposable") else None
    return [run["worktree"], run["brief"], *own_files(run), *([str(store[1])] if store else [])]


def reader_settings(run: dict) -> dict:
    """The researcher: commands only in the sandbox, which sees what is named here; the copy is closed to writing for commands and tools."""
    copy = run["worktree"]
    git = [str(p / ".git") for p in (Path(copy), *(Path(d) for d in (run.get("repo_copy"), (run.get("disposable") or {}).get("at")) if d))]
    return {"agentMode": "", "enableTerminalSandbox": True, "toolPermission": "proceed-in-sandbox", "trustedWorkspaces": [copy],
            # no read_url here: it would open the network for commands; the guard lets the web tools through by name
            "permissions": {"allow": [*(f"write_file({p})" for p in own_files(run)), *(f"read_file({p})" for p in dict.fromkeys([*readable(run), *git]))],
                            "deny": [f"write_file({copy})", "command(git push)", "command(sudo)"]}}


def antigravity_settings(run: dict) -> dict:
    """Settings for one run (`agy --settings`): the owner's saved settings do not change."""
    if run["role"] == "research":
        return reader_settings(run)
    allow = [f"write_file({p})" for p in (*own_files(run), *git_dirs(run))]
    # .git is the only thing auto mode asks about in a window when reading; without it even git log does not work
    store = git_store(run)
    reads = [run["brief"], Path(run["worktree"]) / ".git", *([Path(run["repo_copy"]) / ".git"] if run.get("repo") else []), *([store[1]] if store else [])]
    allow += [*(f"read_file({p})" for p in reads), "read_url(*)"]
    allow += ["command(git add)", "command(git commit)"]
    return {"agentMode": "auto", "enableTerminalSandbox": True, "trustedWorkspaces": [run["worktree"], *([run["cwd"]] if run.get("cwd") else [])],
            # a ban refuses the agent at once; without it a risky command hangs the agent with a window
            "permissions": {"allow": allow, "deny": ["command(git push)", "command(sudo)"]}}


def untrusted_copy(run: dict) -> list[str]:
    """A folder the person has not answered about would hang Codex with its question. The answer for a copy to read is "no": the settings
    and hooks of the project under review do not load. For this launch only; the sandbox is named by its own flag."""
    if not run.get("disposable"):
        return []
    return ["-c", f'projects={{{json.dumps(run["disposable"]["at"], ensure_ascii=False)}={{trust_level="untrusted"}}}}']


CLOSED = ("briefs", "reports", "status", "runs", "terms", "plans", "validation", "problems")  # of the state folder, even if not there yet
# Codex tells the model which folders are closed, and it obeys: it would not write its own report into one of them
OPEN_FILES = (" The folders of briefs, reports and statuses are closed to you because of other agents' files; your own brief is open for reading, "
              "your own report and status named in it for writing: use their full paths.")


def closed_reading(run: dict) -> list[str]:
    """Codex reads the whole disk by default. A researcher is independent: its sandbox does not see what other agents wrote or were told
    (the state folder but for its own brief and the rules) and the recorded chats of the programs. The rest stays readable, the project's
    git data too. No --sandbox here: with it Codex ignores the profile."""
    state, home = Path(run["status_file"]).parent.parent, Path.home()
    codex = Path(os.environ.get("CODEX_HOME") or home / ".codex")
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")
    others = sorted({*CLOSED, *(p.name for p in state.iterdir() if p.is_dir())} - {"core"})
    closed = [*(state / n for n in others), codex / "sessions", claude / "projects", home / ".gemini/antigravity-cli/brain"]
    store = git_store(run)
    needed = {run["worktree"]: "write", **({str(store[1]): "read"} if store else {})}  # named only when a person keeps copies or repositories in the state folder
    rules = {**{str(p): "deny" for p in closed}, **{p: how for p, how in needed.items() if any(c in Path(p).parents for c in closed)},
             str(run["brief"]): "read", **{p: "write" for p in own_files(run)}}
    table = ", ".join(f"{json.dumps(p, ensure_ascii=False)}={json.dumps(how)}" for p, how in rules.items())
    return ["-c", 'default_permissions="reader"', "-c", f'permissions.reader={{extends=":workspace", filesystem={{{table}}}}}']


def argv(run: dict, settings: Path) -> list[str]:
    """The program's command. There is no full access and no skipping of trust here, and there must not be."""
    agent, model, effort = run.get("agent", "claude"), run["model"], run.get("effort")
    pointer = POINTER.format(run["brief"])
    if agent == "claude":
        # no --permission-mode bypassPermissions and no --add-dir: both show a confirmation screen, the agent hangs
        return ["claude", "--settings", str(settings), "--model", model, "--effort", effort, pointer]
    if agent == "codex":
        reads = run["role"] == "research"
        if reads:
            pointer += OPEN_FILES
        roots = json.dumps([*own_files(run), *git_dirs(run)], ensure_ascii=False)
        box = closed_reading(run) if reads else ["--sandbox", "workspace-write", "-c", f"sandbox_workspace_write.writable_roots={roots}"]
        # --no-daemon: Codex's shared server does not see this run's UML_*; -a never: a refusal instead of a window
        return ["codex", "--no-daemon", "--model", model, "-c", f'model_reasoning_effort="{effort}"',
                *box, "--ask-for-approval", "never",
                "--no-alt-screen",  # agent-term keeps past lines only of the plain view
                *untrusted_copy(run), *(["--search"] if reads else []), pointer]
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
        if run["agent"] == "antigravity" and run["role"] == "research":
            env["UML_READS"] = os.pathsep.join(readable(run))
    elif cd:
        pass
    elif run["project"] != "hub" and not run.get("repo"):
        cd = f"cd {shlex.quote('projects/' + run['project'])} && "
    envs = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
    return f"{cd}{envs} {shlex.join(argv(run, settings))}"
