# agent-dispatch

One Claude Code chat runs many others. You give a task to the **dispatcher** chat; it starts a **lead** agent in a separate git worktree, brings you the lead's questions as a numbered list, runs the checks and merges the result.

Words used here: **hub** (also: workshop) is this folder on your computer; **core** is this repository; **owner** is you, the person.

## Install: give the link to your agent

Paste this into Claude Code (terminal or desktop app) or into Codex:

```text
Install this: https://github.com/rataysh/agent-dispatch
```

It follows [INSTALL.md](INSTALL.md): checks Python, Rust and git, says what it is going to install, builds, tests, and connects your repository if you want. You do the logins and the trust question. At the end you get [a short summary](docs/after-install.md) of how to work from then on.

**What changes for you:** you write to one chat, in the desktop app, in a terminal or from the phone through Remote Control. Tasks in different projects run at the same time, each in its own copy. It uses your normal subscription, no separate key; agents in parallel use it up faster.

Before you agree, read [the safety part](#before-you-install-safety). By hand: [Install by hand](#install-by-hand).

**Status: an experiment.** It is one person's working setup, shared as is. Rules, prompts and command output are in English; write in any language, the agents answer in yours; short consents ("go", "publish to the site") are recognised in English, [other languages are plugged in with a words file](tools/dispatch/README.md#other-languages).

## Who it is for

People who already use Claude Code in a terminal, want several tasks going at once, and do not want to watch several windows.

## What it does

- a separate worktree, branch, task file and status file for every task;
- a queue of questions ("waiting for you") with permanent numbers: answer `go 7`;
- a merge queue: scope of changed files, the project's own `checks`, then push;
- hooks that stop agents from force-pushing, skipping git hooks, committing keys, writing outside their scope or deploying without your "go";
- someone else's repository as a **guest**: only a branch is pushed, nothing of ours is added to it;
- its own small terminal holder ([agent-term](tools/agent-term/README.md), Rust): no server, no network port. It works without the rest, too.

## What it does not do

- No window with tabs, no app of its own, no Windows. Agents do not survive a reboot.
- **On Linux nobody has worked with it yet.** It was built, tested and installed on Ubuntu 24.04 once, in December 2026, with stub programs in place of the agents; later changes are not checked on Linux by themselves. Real work with live agents was on macOS only.
- It does not limit spending: each agent is a normal Claude Code session on your plan.

## Before you install: safety

- **Agents have your rights.** A lead runs commands, writes files and reads the web without asking and without a sandbox. Everything you can open, it can open, `~/.ssh` included.
- **The guards catch mistakes, not intent.** An agent talked into it by a malicious page can get around them. The real border is on the server: protect `main` on GitHub.
- **Finished work goes to `origin/main` of the hub by itself**, after the checks. Say "show me first" in the task to hold it. For a work repository use `guest` (below): only a branch leaves.
- `dispatch merge` runs the tests of the branch outside any sandbox, also for Codex and Antigravity.
- **Where code goes:** to Anthropic through Claude Code; to OpenAI or Google only if you start Codex or Antigravity. The `retro` skill puts quotes from your chats on a private claude.ai page, only when you ask for it. Check the rules of your employer.
- **Outside the folder** it creates `~/.local/state/<name>` (tasks, your answers, reports) and `~/agent-copies/<name>` (worktrees), both readable only by you, local branches `wt/*` and lines in `.git/info/exclude`. It reads `~/.claude.json` (trust) and `~/.claude/projects` (chats of the hub, for `retro`).

## What you need

- macOS or Linux, `git`, Python 3.12 (late releases of 3.10 and 3.11 should work too; no packages). The `python3` of macOS is 3.9: `brew install python`;
- [Claude Code](https://code.claude.com/docs), logged in;
- Rust 1.78+ and a C compiler, to build the terminal holder once. macOS: `brew install rust`, `xcode-select --install`. Ubuntu, Debian: [rustup](https://rustup.rs) (the package in Ubuntu 24.04 is too old), `sudo apt install build-essential`.

Not needed: Orca, Codex, Antigravity, `gh`. Agents are Claude Code by default, so it is needed even when your own chat is in Codex. The first build downloads a few Rust libraries. Orca is another place for terminals (`"terminals": "orca"` in `hub.json`).

## Install by hand

The hub is a folder of its own, next to your projects. Replace `my-hub` with any name.

```bash
cd ~
git clone -o core https://github.com/rataysh/agent-dispatch my-hub
cd my-hub
sed -i.bak 's/agent-dispatch/my-hub/g' hub.json && rm hub.json.bak
git commit -am "my hub"

# The hub needs an `origin`. A local one: nothing leaves this computer.
git init --bare -b main ~/my-hub.git
git remote add origin ~/my-hub.git
git push -u origin main

python3 tools/dispatch/terminals.py build
tools/lab-doctor/lab-doctor.sh   # about two minutes: it runs the tests of the guards
```

Prefer GitHub? Instead of the local `origin`: `gh repo create my-hub --private --source . --remote origin --push`.

Then run `claude` in this folder once and choose "Yes, I trust this folder". Without it the first agent stops at the same question.

## First run

In the same folder, in `claude`:

1. Write `/dispatch` — it appoints this chat the dispatcher.
2. Write "in demo, do the task from projects/demo/docs/first-task.md". A lead starts; it asks which words to use for a goodbye.
3. The question arrives as number 1. Answer `go 1`. The lead finishes, and the result is merged into `main` of the hub.

See an agent's screen: `tools/dispatch/dispatch attach <run>`, leave with Ctrl-]. All runs: `tools/dispatch/dispatch status`.

## The dispatcher in Claude Code or in Codex

Claude Code is the main way. Codex works too: it reads [AGENTS.md](AGENTS.md), and the commands are the same. **Codex as the dispatcher works for one person; we are still testing it.**

| | Claude Code | Codex |
| --- | --- | --- |
| Appoint | `/dispatch` | write "you are the dispatcher" |
| An agent finished or asks | the chat wakes up by itself (terminal) | it waits up to 15 minutes after a start; later ask "what is new?" |
| Permission | the usual prompts | the first `tools/dispatch/dispatch` asks to leave the sandbox: allow it and choose not to ask again for this command |
| Guards of the chat itself | on | **none**: nothing stops a force-push, a key written to a file, a deploy, or edits of project code by this chat |

The agents it starts are the same in both cases: Claude agents keep their guards, and every merge goes through the same gates. A lead can be Codex too: say "with Codex"; it works in the sandbox of Codex, without our guards, and the dispatcher merges its branch.

## Your work repository

The repository stays as it is: the project's card and notes live in the hub.

1. Clone it as usual, run `claude` in the clone once and trust the folder.
2. In the hub, create `repos.json`. `url` must be exactly what `git remote get-url origin` prints in the clone:

   ```json
   {"repos": {"shop": {"url": "git@github.com:company/shop.git", "clone": "~/code/shop",
                       "guest": true, "main": "develop", "branch": "feature/"}},
    "projects": {"shop": {"repo": "shop"}}}
   ```

3. Create `projects/shop/PROJECT.md`, the project's card. `checks` is the command that must be green before a merge. Nothing else is needed in that folder:

   ```markdown
   ---
   kind: shop
   publish: none
   checks: npm test
   ---
   # shop — what it is, in one line
   ```
4. Commit and push the hub: these files are read from its `origin/main`. `python3 tools/dispatch/repos.py` checks the connection. Then ask the dispatcher for a task in `shop`.

What `guest` means:

- `dispatch merge` runs the checks and pushes **one branch**, `feature/<run>`, to the repository's own `origin`. It never pushes to the main branch and never force-pushes. The pull request is opened by you, from the link it prints.
- Commits use your git identity, signing and hooks from that clone; the co-author line follows that repository's `.claude/settings.json`.
- Its `CLAUDE.md` and contribution rules come first. Problem notes go to the hub's state folder.
- Only Claude sees the code, unless you add `agents` to the row. Publishing pages from it is closed. Claude Code itself sends what it reads to Anthropic, as always: check that your company allows that.

## Update and remove

Update: `git fetch core && git merge core/main && git push`. Do not edit the core's files, or the merge will conflict; your own hooks go to `hub-settings.json`. Automatic compaction at 300,000 tokens is set there too, for this folder and its agents only.

Remove (what the installing agent added to the computer: `~/.local/state/my-hub/installed.txt`, read it first):

```bash
tools/dispatch/dispatch status            # stop what is running: tools/dispatch/dispatch stop <run>
cd .. && rm -rf my-hub my-hub.git ~/.local/state/my-hub ~/agent-copies/my-hub
git -C ~/code/shop worktree prune         # in each connected repository
git -C ~/code/shop branch --list 'wt/*'   # leftover local branches: delete those you do not need
```

What stays: Claude Code's own records (`~/.claude.json` — trust, `~/.claude/projects` — chats), the Rust download cache in `~/.cargo`, lines in `.git/info/exclude` of a connected repository. The dispatcher chat waits for events for up to 7 days: close it.

## Not tested

- The desktop app as the place of the dispatcher chat: whether it wakes up by itself when an agent finishes. The terminal does.
- A live Codex chat as the dispatcher: the commands and the waiting were tested, the chat itself was not.
- Live agents on Linux: Claude Code, Codex and Antigravity in the terminal holder, and whether they outlive your logout from the system. Other distributions than Ubuntu 24.04, WSL.
- Python 3.10 and 3.11; a company GitHub with SSO or a server other than GitHub.
- The trust question and the login of Claude Code: only a person can pass them, so the automatic check of this guide stops there.

## Change this repository

Files, file names and commit messages here are in English only. Git hooks hold that: in your clone of this repository run `git config core.hooksPath tools/english/hooks`. It is not about your own hub: there you write in any language.

GitHub checks nothing by itself here. The tests of Linux and macOS are started by hand, in a fork too: `gh workflow run check.yml --ref <branch>`.

## License

[MIT](LICENSE). Libraries: [THIRD_PARTY.md](THIRD_PARTY.md).
