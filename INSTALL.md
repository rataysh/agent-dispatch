# INSTALL — for the agent

A person gave you a link to this repository and asked you to install it. Do it for them, step by step. Speak the person's language. Background for people: [README.md](README.md).

If you are Codex: git, builds and the network need commands outside your sandbox. Ask for each one as usual; do not ask for full access.

## Rules

- Install only what is listed here. Before you install a program or write outside the new folder, say in one line what and where. Your usual permission prompts stay on: do not change permission modes or settings to avoid them.
- No `curl … | sh`. The only exception is the official Rust installer from [rustup.rs](https://rustup.rs), on Linux or when there is no Homebrew.
- **Only the person does these; name them one at a time and wait:** a login, a password (`sudo`, so every `apt` or `dnf` command below; Homebrew, Apple tools), the trust question of Claude Code. Never write the trust record in `~/.claude.json` yourself, never ask for a password or a token.
- Do not touch `~/.claude/settings.json` or `~/.codex`. Nothing here needs it.
- A check failed: read the error, fix the cause, repeat the check. Failed twice: stop, show the error and what you tried. Do not skip a step and do not report success without its check.

## 0. One message: what it is, questions, plan

First run the checks of step 1: they change nothing. Then write one message in the person's language:

- **What it is**, in one line: one chat that takes tasks and starts agents, each in its own copy of the files.
- **Questions:** the name of the folder (default `my-hub`; letters, digits and `-`); where to put it (default: the home folder); whether to connect a repository now (path of its clone; default: later). If git has no name or email — which ones to sign commits with; this one has no default.
- **Plan:** the programs you will install, or "nothing"; what appears: the folder, `<folder>.git` next to it, `~/.local/state/<name>` and `~/agent-copies/<name>`, a few Rust libraries in `~/.cargo`; about five minutes.
- **What to know:** agents run commands with the person's rights and without asking; the rest is in README "Before you install: safety", say it in three or four lines.

Wait for a clear yes. The defaults cover only unanswered questions, not the yes.

Below, `~/my-hub` stands for the chosen folder and `my-hub` for the chosen name. `~/.local/state` and `~/agent-copies` always stay in the home folder.

## 1. Programs

```bash
uname -s; git config --global user.name; git config --global user.email
git --version; python3 --version; cargo --version; claude --version
python3 -c 'import sys, tarfile; sys.exit(sys.version_info < (3, 10) or not hasattr(tarfile, "data_filter"))' && echo python ok
"$SHELL" -lic 'command -v python3 claude cargo'
```

- `Darwin` is macOS. `Linux`: the tests and these steps pass on Ubuntu 24.04, but no person has worked with live agents there yet; say so and ask whether to go on. Anything else: Windows does not work, stop.

On macOS:

- No `git`, or macOS asks for developer tools: the person runs `xcode-select --install` and presses Install.
- Python is not ok (3.9 of macOS): `brew install python`. No `cargo`, or older than 1.78: `brew install rust`.
- No Homebrew: do not install it. Python — the person downloads it from python.org; Rust — the official installer from rustup.rs.
- `claude` is missing (you may be running in the desktop app): `brew install --cask claude-code`, then the person runs `claude` once and logs in.

On Linux (the commands are for Ubuntu and Debian; elsewhere the same packages under their own names):

- No `git`, `python3` or C compiler (`cc --version`): `sudo apt install git python3 build-essential`.
- Python is not ok: the distribution is too old for this; stop and say so. Do not replace the system Python.
- No `cargo`, or older than 1.78 (the package in Ubuntu 24.04 is): the official installer from rustup.rs. Then open a new shell, or run `. "$HOME/.cargo/env"`.
- `claude` is missing: the person installs it by the [official guide](https://code.claude.com/docs/en/setup), runs `claude` once and logs in.

`claude` is older than 2.1.329: ask to update.

**Check:** `python ok` is printed, and the last line gives three paths. Agents start through this login shell, so a program that only your own shell sees is not enough.

## 2. The folder

```bash
git clone -o core <the link you were given> ~/my-hub
cd ~/my-hub
```

The folder exists already: do not delete it, ask for another name. Git had no name or email: set the ones the person gave, for this folder only (`git config user.name "…"`, without `--global`).

```bash
sed -i.bak 's/agent-dispatch/my-hub/g' hub.json && rm hub.json.bak
git commit -am "my hub"
git init --bare -b main ~/my-hub.git
git remote add origin ~/my-hub.git
git push -u origin main
```

`origin` here is a folder on this computer: nothing leaves it.

**Check:** `python3 tools/dispatch/workshop.py` shows the new name; `git status -sb` shows `main...origin/main`.

## 3. The terminal holder

```bash
python3 tools/dispatch/terminals.py build
```

Up to a minute; downloads a few Rust libraries from crates.io. **Check:** `python3 tools/dispatch/terminals.py check` prints a path, exit code 0.

## 4. The machine

Takes about two minutes: give the command a timeout of 5 minutes.

```bash
tools/lab-doctor/lab-doctor.sh
```

**Check:** no line says `error`, and `claude`, `agent-term`, `python3`, `hook-contracts`, `hook-guards` say `ok`. `gh missing` is fine.

## 5. Automatic compaction at 300,000 tokens

Already set for the chats of this folder and for every agent it starts (`hub-settings.json`). The person's own settings stay as they are, and other folders are not affected.

**Check:** `grep autoCompactWindow .claude/settings.json hub-settings.json` finds `300000`. A model with a smaller window compacts at its own limit. If `echo "$CLAUDE_CODE_AUTO_COMPACT_WINDOW"` prints something, that variable wins: tell the person, do not change it.

Codex has a setting of the same kind, `model_auto_compact_token_limit` in `config.toml`. It is not set here; do it only if the person asks.

## 6. Trust: the person's step

Ask the person to run `cd ~/my-hub && claude`, log in if it asks, choose "Yes, I trust this folder" and type `/exit`. In the desktop app, choosing this folder with **Open folder…** does the same. You cannot do this step for them; without it the guards do not run and the first agent stops at the same question. If they want to do it later, go on and repeat it in the final message.

## 7. A repository of the person (only if they asked)

Follow README "Your work repository". Take the facts from the clone, do not guess:

```bash
git -C <clone> remote get-url origin
git -C <clone> symbolic-ref --short refs/remotes/origin/HEAD
```

- `url` is the first line exactly; `main` is the second without `origin/`; `guest` is `true`; `branch` — by the rules of that repository (its CONTRIBUTING or CLAUDE.md), otherwise `feature/`.
- `checks` is the test command of that repository. Not sure, or it tests nothing — tell the person and ask.
- Write only `repos.json` and `projects/<project>/PROJECT.md` (the short card from README) in the hub, commit, push. Add nothing to the repository itself.
- The person opens `claude` in that clone once and trusts it, if they have not yet.

**Check:** `python3 tools/dispatch/repos.py` prints `ok` for the project; "left to do" there is the trust of the person, not an error. `git status --short` is empty in both folders, and `git -C <clone> log -1` shows the same commit as before.

## 8. The end

1. Create the folder (`mkdir -p ~/.local/state/my-hub`) and write what you installed into `~/.local/state/my-hub/installed.txt` (programs and versions, or "programs: nothing"; the full paths of the folder and of its `.git` storage; Rust libraries in `~/.cargo`): it is needed for removal.
2. Print the summary from [docs/after-install.md](docs/after-install.md) in the person's language, with the real name and path in it. If the person works in Codex, put the item "In Codex instead" first and follow README "The dispatcher in Claude Code or in Codex". Do not add claims of your own.
3. Under it, list what is still for the person to do — first of all trust, step 6, and the same in the connected repository — and every step that was not done or not checked.
