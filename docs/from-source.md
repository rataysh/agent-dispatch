# The second way: the repository itself as a workshop

Most people need [the plugin](../README.md), not this. This way is for those who change the tool itself or want one folder with everything: rules, projects and their code, the review of chats (`retro`). The plugin and such a folder have different states and do not get in each other's way; do not run two dispatchers for the same project.

Words used here: **hub** (also: workshop) is this folder on your computer; **core** is this repository; **owner** is you, the person.

What is different from the plugin:

- the hooks work in every chat opened in this folder, and only there;
- finished work on the hub and its own projects goes to `origin/main` of the hub by itself after the checks, unless you say "show me first";
- the `retro` skill puts quotes from your chats on a private claude.ai page, only when you ask for it;
- the state is in `~/.local/state/<name>`, the agents' copies in `~/agent-copies/<name>`.

You need the same programs as for the plugin, and Claude Code even if your own chat is in Codex. [Safety](../README.md#safety) is the same, with two differences: Gemini (Antigravity) can also be a lead or a worker here and change files in its copy (an ordinary folder it only reads, here too), and a connected repository's own `.claude` settings do not work in its agents.

## 1. The folder

Next to your projects. Replace `my-hub` with any name.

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
```

Prefer GitHub? Instead of the local `origin`: `gh repo create my-hub --private --source . --remote origin --push`.

Check: `python3 tools/dispatch/workshop.py` shows the new name; `git status -sb` shows `main...origin/main`.

## 2. The terminal holder and the machine

```bash
python3 tools/dispatch/terminals.py build
tools/lab-doctor/lab-doctor.sh   # about two minutes: it runs the tests of the guards
```

Check: no line says `error`; `claude`, `agent-term`, `python3`, `hook-contracts` and `hook-guards` say `ok`. `gh missing` is fine.

## 3. Trust and the first run

Run `claude` in this folder once and choose "Yes, I trust this folder": without it the guards do not run and the first agent stops at the same question. In the same chat:

1. Write `/dispatch`: it appoints this chat the dispatcher.
2. Write "in demo, do the task from projects/demo/docs/first-task.md". A lead starts; it asks which words to use for a goodbye.
3. The question arrives as number 1. Answer `go 1`. The lead finishes, and the result is merged into `main` of the hub.

See an agent's screen: `tools/dispatch/dispatch attach <run>`, leave with Ctrl-]. All runs: `tools/dispatch/dispatch status`.

In Codex: run `codex` here and write "you are the dispatcher"; it reads [AGENTS.md](../AGENTS.md). **That chat has no guards**: nothing stops a force-push, a key written to a file or a deploy by it.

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

Remove:

```bash
tools/dispatch/dispatch status            # stop what is running: tools/dispatch/dispatch stop <run>
cd .. && rm -rf my-hub my-hub.git ~/.local/state/my-hub ~/agent-copies/my-hub
git -C ~/code/shop worktree prune         # in each connected repository
git -C ~/code/shop branch --list 'wt/*'   # leftover local branches: delete those you do not need
```

What stays: Claude Code's own records (`~/.claude.json` — trust, `~/.claude/projects` — chats), the Rust download cache in `~/.cargo`. The dispatcher chat waits for events for up to 7 days: close it.
