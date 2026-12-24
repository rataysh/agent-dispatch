# agent-dispatch

A plugin for **Claude Code** and **Codex**: one chat runs many others. You give a task to the **dispatcher** chat; it starts an agent for it in a separate terminal, brings you the agent's questions as a numbered list, runs the project's checks and hands over the result. You keep working in your own folders: no files of the plugin are added to them.

**Status: an experiment**, one person's working setup, shared as is. macOS; on Linux nobody has worked with it yet; no Windows. The first start builds a small program with Rust.

## Who it is for

People who already use Claude Code or Codex, want several tasks going at once, and do not want to watch several windows. It uses your ordinary subscription, no separate key; agents in parallel use it up faster, and the plugin does not limit that. Claude agents run on Opus unless you name another model.

## Install

Never used a terminal much? Go by [First start, step by step](#first-start-step-by-step). In short, you need:

- macOS (or Linux, at your own risk), `git` 2.41 or newer (`git --version`; with an older one `dispatch merge` refuses: it does not see everything in the search for keys);
- Python 3.12 or newer (late releases of 3.10 and 3.11 will do), as `python3`. The one that comes with macOS is older: `brew install python`;
- Rust 1.78+ and a C compiler, once, for the terminal holder: `brew install rust`, `xcode-select --install`. Ubuntu, Debian: [rustup](https://rustup.rs) and `sudo apt install build-essential`;
- a login shell that is zsh (what a Mac has) or bash: agents start through it; csh works, fish is not tested;
- [Claude Code](https://code.claude.com/docs) 2.1.329 or newer, logged in: agents are Claude Code by default. If you work in Codex only, its agents are Codex too.

First read [what it may do on your computer](#safety), above all what stops a publication and what does not.

**Claude Code**, in a terminal:

```bash
claude plugin marketplace add https://github.com/rataysh/agent-dispatch
claude plugin install agent-dispatch@agent-dispatch
```

**Codex**:

```bash
codex plugin marketplace add https://github.com/rataysh/agent-dispatch
codex plugin add agent-dispatch@agent-dispatch
```

At the next start Codex asks you to review the plugin's hooks. Without them everything works except the guards and the memory of the dispatcher's chat.

Or give the link to your agent: "Install this: https://github.com/rataysh/agent-dispatch". It follows [INSTALL.md](INSTALL.md).

## First start, step by step

For a Mac on which nothing is set up yet. Go to the next step only when the check is right.

1. **Terminal.** Press Cmd+Space, type `Terminal`, press Enter. Commands are pasted there one at a time, each with Enter.
2. **Apple's tools** (git and a compiler): `xcode-select --install`, agree in the window and wait for its end.
3. **Python and Rust**, one of two ways:
   - [Homebrew](https://brew.sh), a common installer of programs: do what its page says, also the lines "Next steps" it prints at the end. Then `brew install python rust`.
   - Without it: Python from [python.org](https://www.python.org/downloads/), Rust from [rustup.rs](https://rustup.rs).
4. **Claude Code:** install it [as its page says](https://code.claude.com/docs/en/setup), type `claude`, sign in with your subscription, leave with `/exit`.
5. **Close the terminal window and open a new one**: the old one does not see new programs. Check:

   | Type | It should say |
   | --- | --- |
   | `git --version` | 2.41 or newer; older — update Apple's tools in System Settings → General → Software Update, or `brew install git` |
   | `python3 --version` | 3.12 or newer; 3.9 is Apple's own: step 3 is not done, or the window is an old one |
   | `cargo --version` | 1.78 or newer |
   | `cc --version` | a version, not an error |
   | `claude --version` | 2.1.329 or newer; older — `claude update` |

6. **The plugin.** Read [Safety](#safety) first: agents work with your rights and do not ask. Then the two commands for Claude Code from [Install](#install). Check: `claude plugin list` shows agent-dispatch, enabled.
7. **A folder to try on**, not your real work: `mkdir ~/agent-try && cd ~/agent-try && claude`, answer that you trust the folder, `/exit`.
8. **The dispatcher.** `cd ~ && claude`, then type `/agent-dispatch:dispatch`. It answers with the link of your board; open it in a browser. If Claude Code asks whether it may run a command that ends in `tools/dispatch/dispatch`, that is the plugin's own command.
9. **A first task.** Write "connect ~/agent-try, there are no tests", then "in agent-try, write a file hello.txt with a short poem". The first start takes up to a minute more. Check: the task is on the board under "In work", and at the end hello.txt is in the folder: `open ~/agent-try`.

It works? Connect a real project. Something is not as written here? Give the dispatcher, or any Claude chat, the words of the error.

## First run

1. Open a new chat, in any folder, and type `/agent-dispatch:dispatch` (Codex: `$agent-dispatch:dispatch`). This chat is the dispatcher now; other chats stay ordinary. If Claude Code asks about its command `…/tools/dispatch/dispatch` each time, you may allow it for good: otherwise a chat that woke up while you were away waits at that question.
2. Write "connect ~/Documents/site" — a git repository or an ordinary folder. The dispatcher says what is left to you: open that folder once in the program that will work there and answer that you trust it. Tell it also which command tests the project, if there is one.
3. Give a task in plain words, in any language: "in site, make the header sticky". The first start builds the terminal holder: up to a minute, a few Rust libraries are downloaded.
4. Questions come with numbers: "go 1", "2 — no, the blue one". "What is running?" shows the rest.
5. The dispatcher's first answer has the link of your **board**, a live page: what waits for you, what is in work and what is next. Each card says why it is there and what to do; a button copies the answer for the chat, or takes off what you have read or done. For another language say "make the page German".
6. Closed the chat or restarted the computer? Open a new chat and type `/agent-dispatch:dispatch` again: projects, cards and the link of the board are the same. Agents that were working stop with a restart; ask the dispatcher what was cut off.

The board has three modes. Tell the dispatcher which one you want; "which mode is the board in?" shows the present one.

| Say | You get | You do | To know |
| --- | --- | --- | --- |
| nothing, it is so from the start | the live page on this computer | nothing | "also in my home network" opens it to a phone at home, over plain http |
| "make the board an artifact" | a private page on claude.ai, for the phone too | nothing; needs Claude Code | a still copy: it changes when the dispatcher publishes it, costs tokens, and the texts of your tasks go to claude.ai |
| "open the board on my phone through Tailscale" | the live page on the phone, from anywhere, no agent in between | set up [Tailscale](https://tailscale.com) once; the dispatcher goes through it with you | the most work and the best result; its free plan is for non-commercial use |

Going to another mode closes the way before it; only a page already on claude.ai stays there until you delete it.

| | A git repository with a server | An ordinary folder |
| --- | --- | --- |
| Where the agent works | in a separate copy, several at once | in the folder itself, one at a time |
| The result | a branch on that server; you merge it | already in the folder |
| The way back | do not merge the branch | a snapshot before the work: "bring it back" |

A git repository without a remote named `origin` counts as an ordinary folder: agents change the files right there. `connect` says which of the two it is, before the first task.

If you ask to connect a repository as your own, finished work goes straight into its main branch after the checks. This way needs a card inside that repository, a file `PROJECT.md` that you commit and push; its first lines are `---`, `publish: none`, `checks: <your test command>`, `---`. Say "show me first" in a task to hold it. Until `merge` nothing of the work is on the server, the agent's branch neither. After it the folder where you have the main branch open is brought up to date too, by a plain fast-forward. A file there that git does not have, an ignored one included, and an edit you have not committed are not touched: if they are in the way, the folder stays as it was and the answer says so apart from "sent".

**Claude Code or Codex as the dispatcher.** Claude Code is the main way: the chat wakes up by itself when an agent finishes or asks. In Codex it wakes up too, while the chat is open: a small watcher of the plugin puts a short message into it (`codex queue`; an old Codex does not have it: update). It starts by itself once you have approved the plugin's hooks (`/hooks`), otherwise with the first command you let out of the sandbox. If it does not run, the dispatcher says so; then ask "what is new?".

**Limits of `connect`.** An ordinary folder: up to 200,000 files and folders, and 5 GiB must stay free on the disk after its snapshot. No agent at all starts with less than 15 GB free or on a computer that is overloaded. A project's short name has Latin letters, digits and dashes: for a folder named otherwise say one, "connect that folder, name it my-site" (`--name my-site`). The name `hub` is taken by the tool itself: a folder called so needs another name too. Git must know the main branch of `origin`; if it does not, run `git remote set-head origin --auto` in that repository.

To look at an agent's screen, ask the dispatcher for the command; leave the screen with Ctrl-].

## Switch off, update, remove

**Off and on:** `/agent-dispatch:off` and `/agent-dispatch:on` (Codex: `$agent-dispatch:off`, `$agent-dispatch:on`), or ask the dispatcher. Off, every chat works as if nothing were installed, at once, open chats included. Nothing new starts, connects, merges or is brought back, and nothing is sent to agents, your answers included. A start or a message that has already begun is finished first, and the agent is named in the reply; if that takes longer than 40 seconds, the reply says to look at the status a little later. Agents that work at that moment finish and wait; a merge whose checks are running stops before it sends anything, a sending that has begun ends. Nothing is deleted. `claude plugin disable agent-dispatch` also works, but an open chat notices it only after `/reload-plugins`.

**Update:** agents that are working keep the version they started with. What is new: [CHANGELOG.md](CHANGELOG.md).

```bash
claude plugin marketplace update agent-dispatch && claude plugin update agent-dispatch@agent-dispatch
codex plugin marketplace upgrade agent-dispatch && codex plugin add agent-dispatch@agent-dispatch
```

**Remove:** first ask the dispatcher what is running and to stop it, then:

```bash
claude plugin uninstall agent-dispatch@agent-dispatch && claude plugin marketplace remove agent-dispatch
codex plugin remove agent-dispatch@agent-dispatch && codex plugin marketplace remove agent-dispatch
```

Your folders stay. Delete them if you do not need them:

| Folder | What is in it |
| --- | --- |
| `~/agent-dispatch` | yours: the list of projects, rules, backlog, projects' cards. If something was already at that place on the first run, it is not touched and yours is `~/agent-dispatch-personal`. The exact path is the line `home` in `~/.local/state/agent-dispatch-plugin/core/engine.json`: look there before you delete |
| `~/.local/state/agent-dispatch-plugin` | tasks, your answers, reports, snapshots of ordinary folders and what "bring it back" took away, a working copy of the tool |
| `~/agent-copies/agent-dispatch-plugin` | the copies agents work in. Look for work that is not sent yet before deleting |

In a connected git repository there may also be local branches `wt/*` (`git worktree prune`, then delete those you do not need). Claude Code and Codex keep their own records: which folders you trust and the chats of the agents. Rust keeps the downloaded libraries in `~/.cargo`.

A new installation finds your folder by the record in `~/.local/state/agent-dispatch-plugin`. If you deleted that one, name the folder: start the chat once as `AGENT_DISPATCH_HOME=~/agent-dispatch claude`. If you deleted only `~/agent-dispatch`, the dispatcher will not start: put it back, or make an empty folder and name it the same way.

## Safety

- **Agents have your rights.** A Claude agent runs commands, writes files and reads the web without asking and without a sandbox. Everything you can open, it can open, `~/.ssh` included. In an ordinary folder it changes your real files; the snapshot is of that folder only. A Codex agent works in the sandbox of Codex and never asks for more. Gemini (Antigravity) only does research: it reads a disposable copy in its sandbox and writes one report. Hooks and settings a project brings in its own `.claude` may work in its agents too.
- **The guards catch mistakes, not intent.** They read the command or the edit before it runs, and see what is written there, not what a script does inside. They stop the dispatcher and Claude agents from force-pushing, skipping git hooks and writing keys into files with the editing tools, and agents from editing files outside the task. The dispatcher's chat does not edit your projects with its editing tools, ordinary folders included: a lead does, after a snapshot. It also does not work instead of an agent while you wait: after two looks of its own for one message (a file of a project, the web, a script) the next is refused, and it hands the task over. In Codex the dispatcher's guards see commands only, not edits of files, and only if you approved the hooks. An agent talked into it by a malicious page can get around them. The real border is on the server: protect the main branch there.
  - *Opened:* a command inside another one is judged as if it were written directly: `sh -c`, `eval`, `$(…)`, `npx`, `npx -c`, `npm exec` and the same of `pnpm`, `yarn`, `bun`, `find -exec`, `xargs`, `script`, `parallel`, `git rebase -x`, `cross-env`, `dotenv` and a few more ([the list](.claude/hooks/wrappers.py)).
  - *Not seen by any guard:* what a file runs (a script, a Makefile, a package.json script, a git alias); code of another language (in `python3 -c` and `node -e` only a command written there as it is, `os.system("git push")`, is seen, not one put together); a line handed over through a pipe (`echo '…' | sh`), `ssh`, `su -c`, `watch`, `flock`, `trap`, `env -S`; a launcher that is not on the list, unless its command stands after `--` (`npx some-launcher git push`); a name put together while the command runs. A few requests inside such code are looked for only if a project describes them.
- **Publishing: a guard against an agent's accident, not a security border.** It reads the text of the command. The real protection is not to be logged in on this computer to npm and to servers the agents do not need: what your computer can publish, an agent can too.
  - *Stopped* for the dispatcher and Claude agents: a command of `npm`, `pnpm`, `yarn`, `bun` or `npx` (also through `corepack`) with "publish", "deploy" or "release" in it, inside a script's name too (`npm run deploy:test`, `npm run build:release`) and inside the commands listed above as opened, and `deprecate` and changes of `dist-tag`; deploys by `vercel`, `netlify`, `firebase`, `wrangler`. If it is not clear what the command runs, it is stopped as well.
  - *Goes through* even with such a word: reading and installing packages, tests, linters and a release build (`npm run build -- --release`), `npm publish --dry-run`. A harmless command is sometimes stopped: the refusal says why, and you can run it yourself.
  - *Not recognised at all:* a script of your own (`./ship.sh`, `make deploy`, `python3 deploy.py`), a package.json script with another name, even if it publishes inside (`npm run build`, tests, your project's checks), a direct request to a server (`curl`), a name put together while the command runs, `vercel` without `--prod` or `deploy` behind a launcher that is not on the list (`npx some-launcher vercel`), other tools (`npx gh-pages`, `cargo publish`, `twine upload`, `docker push`, `gh release create` in the dispatcher's chat), a server that publishes on every push. A Codex agent has no such guard, only its sandbox.
- **Sending code:** in a project you connected and in an ordinary folder a Claude agent is refused `git push`; the work leaves by `dispatch merge`. (In [the second way](#the-second-way-a-copy-of-this-repository) an agent on the workshop's own projects can push its branch, without the search below.) Before that every commit is searched for keys of known kinds, messages included; a binary file is judged by its name only, and a key of an unknown kind is not noticed. In an ordinary folder there is no merge and no such search, and a push from there is refused to agents too. The dispatcher's chat may push when you ask it, without that search.
- **Other chats:** the plugin's hook starts in every chat, and leaves at once unless the chat is the dispatcher. It gets the whole event from the program, your message and the folder's path included, and stores nothing. A message with the word "dispatch" in it is also checked by a local script: is it an appointment. Besides the command, a message that is only "you are the dispatcher" or begins with `/dispatch` appoints the chat.
- **What runs on your computer:** the project's own checks at `merge`, outside any sandbox. They include tests the agent has just written, so at this step the code of a Codex agent leaves its sandbox too. For the dispatcher's chat, a watcher that waits for agents (in Claude Code for up to 7 days at a time, in Codex while the chat is the dispatcher) and clears the copies and terminals of finished tasks. The terminal holder, built on your computer from [its sources](tools/agent-term/README.md): no server, no network port.
- **The live page:** while there is a dispatcher, a small local server shows it: from it one can only look and take off a card that no agent waits for, port 8377 or the next free one, only to this computer, only by a link with a long secret. Opened for a phone it answers in the home network too, over plain http: whoever controls that network could read it, so not in a café. As an artifact a copy of it, with the texts of your tasks, lies on claude.ai, private until you share it, and stays there until you delete it. Through Tailscale it stays on this computer only: `dispatch page --mode tailscale` lets in the one name of this computer in your private network, over https and only with your login, and refuses while something there is unsafe, such as Funnel or a page you have not declared (`--also /notes=8500` declares one). In the Tailscale console allow the phone only port 443 of this computer: by default your devices reach every port of each other. `dispatch page --mode local` closes both ways to a phone. `dispatch page --off` switches it off, `--new-link` replaces the link.
- **What leaves your computer:** the plugin has no server and no statistics. The board goes to claude.ai only in the mode artifact. What agents read goes to Anthropic through Claude Code, to OpenAI through Codex, or to Google through Antigravity. `git` fetches and pushes to the servers of your own projects. The first build downloads Rust libraries from crates.io. Check the rules of your employer.
- **What it does not change:** settings of Claude Code and Codex. It only reads there whether you trust a folder and whether the plugin is on.
- **Snapshots are full copies** of an ordinary folder, files with keys included. The last 5 stay in the state folder, readable only by you, also after you remove the plugin. "Bring it back" shows a list first and takes back exactly that list; if the folder was replaced or changed since, it refuses. What it takes away is kept until you delete it.
- **Keys in addresses:** a repository whose `origin` has a password, a token or any parameter in it (`https://user:token@server.example/…`, `…?access=…`) is not connected: the address would be copied into records. Keep the key in git's credential helper or use ssh.
- **The plugin's folders are yours only.** The state folder and the folder of copies are closed to other users of the computer: if yours was open to them, its rights are changed (`chmod 700`). If one belongs to somebody else, or is a link to an open folder, nothing starts. The same if others can change your personal folder or what is taken from it.

## Not tested

- Linux: built and tested on Ubuntu 24.04 once, in December 2026, before it became a plugin, with stub programs in place of the agents. Real work was on macOS only.
- Codex as the dispatcher with approved hooks: a live chat without them took a task, a question, an answer and a merge (Codex 0.179.0, one run). Waking was tried on one open idle chat of the same version, started without Codex's shared server: the message came and the turn began within ten seconds.
- Agents started from fish: csh and tcsh are tested, fish is not.
- The desktop app: whether the dispatcher chat wakes up there by itself. The terminal does.
- Python 3.10 and 3.11; a company GitHub with SSO or a server other than GitHub.

Agents do not survive a reboot. There is no window with tabs.

## The second way: a copy of this repository

Before the plugin this repository was cloned whole and became a workshop: its own rules, projects inside it, the review of chats (`retro`). That still works, for those who want to change the tool itself: [docs/from-source.md](docs/from-source.md). Most people need the plugin.

## Change this repository

The plugin in `plugins/` is built, do not edit it there: change the sources, then `python3 tools/plugin/build.py`; more in [tools/plugin/README.md](tools/plugin/README.md). Files, file names and commit messages are in English only; `git config core.hooksPath tools/english/hooks` holds that. GitHub checks nothing by itself here: `gh workflow run check.yml --ref <branch>` starts the tests of Linux and macOS.

## License

[MIT](LICENSE). Libraries: [THIRD_PARTY.md](THIRD_PARTY.md).
