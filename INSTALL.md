# INSTALL — for the agent

A person gave you a link to this repository and asked you to install it. It is a plugin for Claude Code and Codex. Do it for them, step by step, in their language. Background for people: [README.md](README.md).

## Rules

- Install only what is listed here. Before you install a program, say in one line what and where. Do not change permission modes or settings to avoid prompts.
- No `curl … | sh`. The only exception is the official Rust installer from [rustup.rs](https://rustup.rs), on Linux or when there is no Homebrew.
- **Only the person does these; name them one at a time and wait:** a login, a password (`sudo`, Homebrew, Apple tools), the trust question of Claude Code or Codex, the review of hooks in Codex. Never write such a record yourself, never ask for a password or a token.
- A check failed: read the error, fix the cause, repeat. Failed twice: stop, show the error. Do not report success without the check.

## 1. Look, then ask once

These change nothing:

```bash
uname -s; git --version; python3 --version; cargo --version; cc --version; claude --version; codex --version
python3 -c 'import sys, tarfile; sys.exit(sys.version_info < (3, 10) or not hasattr(tarfile, "data_filter"))' && echo python ok
python3 -c 'import re, subprocess, sys; sys.exit(tuple(map(int, re.findall(r"\d+", subprocess.check_output(["git", "--version"], text=True))[:2])) < (2, 41))' && echo git ok
"$SHELL" -lic 'command -v python3 claude codex cargo'
```

`Darwin` is macOS. `Linux`: nobody has worked with live agents there; say so and ask whether to go on. Windows does not work: stop.

Then one message: what it is (one chat that takes tasks and starts agents); the programs you will install, or "nothing"; three or four lines from README "Safety"; two of them are always there:

- agents run commands with the person's rights and without asking;
- the guard on publishing is against an agent's accident, it is not a security border. Claude agents are refused commands of npm, pnpm, yarn, bun and npx with publish, deploy or release in them, and deploys by `vercel`, `netlify`, `firebase`, `wrangler`. A project's own script, a script with another name, a direct request to a server, `cargo publish`, `docker push`, `make deploy` are not recognised. The real protection: do not stay logged in here to npm and to servers the agents do not need.

Wait for a clear yes.

## 2. Programs

- No `git` or `cc`: macOS — the person runs `xcode-select --install`; Ubuntu, Debian — `sudo apt install git build-essential`.
- Git is not ok (older than 2.41): `brew install git`; without Homebrew the person updates Apple's Command Line Tools in System Settings → General → Software Update, and if git is still old, decides about Homebrew; on Linux the distribution is too old: stop and say so.
- Python is not ok (macOS has 3.9): `brew install python`. On Linux the distribution is too old: stop, do not replace the system Python.
- No `cargo`, or older than 1.78: `brew install rust`, or the official installer from rustup.rs.
- No Homebrew: do not install it. Python — from python.org, Rust — from rustup.rs.
- `claude` older than 2.1.329: ask to update.

Installed something? The person opens a **new terminal window**: an old one, and a chat in it, does not see new programs.

**Check:** `python ok` and `git ok` are printed, and the last line of step 1 finds `python3`, `cargo` and `claude` or `codex`: agents start through this login shell. zsh, bash and csh are tested, fish is not.

## 3. The plugin

For Claude Code:

```bash
claude plugin marketplace add https://github.com/rataysh/agent-dispatch
claude plugin install agent-dispatch@agent-dispatch
```

For Codex (the network and `~/.codex` are outside your sandbox: ask for each command as usual):

```bash
codex plugin marketplace add https://github.com/rataysh/agent-dispatch
codex plugin add agent-dispatch@agent-dispatch
```

**Check:** `claude plugin list` or `codex plugin list` shows agent-dispatch as enabled.

## 4. Tell the person

1. Open a **new** chat, in a new terminal window if programs were installed, and type `/agent-dispatch:dispatch` (Codex: `$agent-dispatch:dispatch`; at its start Codex asks to review the plugin's hooks). You cannot do it for them: only the person appoints the dispatcher.
2. Then write "connect <folder>" and give a task in plain words. A git repository with a remote named `origin` — agents work in copies; without one, or an ordinary folder — right in its files, after a snapshot. If they ask to connect a repository as their own, finished work goes straight into its main branch, and their folder with that branch is brought up to date, unless a file git does not have or an edit there is in the way: then the folder stays as it was, and the dispatcher says so. Limits: README "Limits of `connect`". The first start takes up to a minute more: it builds the terminal holder.
3. Off and on: `/agent-dispatch:off`, `/agent-dispatch:on` (Codex: `$agent-dispatch:off`, `$agent-dispatch:on`). Removal: README "Switch off, update, remove".
4. What you installed, and every step that was not done or not checked.
