# Claude hooks: offline tests

The common process — [CLAUDE.md](../../CLAUDE.md) and the `dispatch` skill. Codex hooks are not connected: what is launched through `dispatch start` is held by its sandbox.

- Settings are put together from two parts: common — `tools/dispatch/chat-settings.json` (the chat in the root) and `tools/dispatch/agent-settings.json` (launched agents); the workshop's own — `hub-settings.json` in the root, optional: `{"chat": {"permissions": {…}, "hooks": {…}}, "agents": {…}}`. Own things are only added, they cannot remove common ones. `.claude/settings.json` is not edited by hand: `python3 tools/dispatch/own_settings.py` writes it, a test holds the match; `dispatch start` assembles the same for agents.
- Context is not limited by a hook: agents compact themselves, the state is in `$UML_STATUS`, `recall` returns it.
- `secret-guard.py` still understands the `apply_patch` payload (added lines) — this is hook code in `.claude/hooks`, not checked here.

## Checks

`python3 -B tools/agent-hooks/test_hooks.py` — offline regressions: secret protection, git guard with a stubbed Git, broken input does not get in the way of an ordinary chat. No real secrets and no commit/fetch operations in tests. Tests of guards lie next to the hooks: `python3 -B -m unittest discover -s .claude/hooks -p 'test_*.py'`. `lab-doctor` runs both sets. All tests of the folder: `python3 -B -m unittest discover -s tools/agent-hooks`.

This does not check that the runtime delivers events: after changing project settings restart the chat.

## Dispatcher hooks (agents launched by `tools/dispatch/dispatch`)

Agreements — [tools/dispatch/CONTRACT.md](../dispatch/CONTRACT.md). An agent gets `claude --settings <assembled settings file>` and the variables `UML_ROLE`, `UML_STATUS`, `UML_BRIEF`, `UML_HUB`; the dispatcher has none.

- `agent-settings.json`: `permissions.deny: AskUserQuestion`; common hub hooks (`secret-guard`, `dispatch-guard`, `git-guard`, `publish-guard`, `scope-guard`, `git-behind-guard`, `subagent-model-guard`, `recall`) through `hub-hook.sh <name>` — the path `${UML_HUB:-$(git rev-parse --show-toplevel)}`, works from `projects/<project>`. A session in the hub root loads the root `.claude/settings.json` too: `hub-hook.sh` stays silent only there — the hook fires once. Project settings do not switch off the guard.
- `.claude/hooks/ask-guard.py` — PreToolUse `AskUserQuestion`: for the dispatcher — a refusal "Ask as text in the answer" (root settings: an open window stops the watcher), with `UML_ROLE` a refusal "Questions go only through the status: write needs_owner…". A backup line for `permissions.deny`; in `claude -p` there is no question tool at all.
- `.claude/hooks/status-gate.py` — `UserPromptSubmit` remembers the start of the turn (`$UML_STATE/turns/`, `UML_TURN_DIR` overrides); `Stop` of a lead and a worker blocks the end of a turn once if `$UML_STATUS` is missing, has no `state:`/`next:`, was not rewritten in this turn or `needs_owner` is in the wrong form. For a lead `done` — only with `shipped`, `nothing_to_ship` or an open `needs_owner` and "not verified" in the last message; this message is saved to `$UML_STATE/reports/<run>.md`, under the report the agent wrote there itself, if there is one (`tools/dispatch/reports.py`). A repeated `Stop` (`stop_hook_active`) passes.
- `.claude/hooks/recall.py` — `SessionStart` `startup|compact|resume` (on `startup` — only if the status already has `next`): to the dispatcher — "take the state from `dispatch recover`"; with `UML_BRIEF` it prints ≤ 1 KB — the brief path, the status, its `next:` and "re-read the brief and continue the top open line".
- Bans by role (the common part — `hooklib.py`; an ordinary chat without a role is not touched; for an agent and the dispatcher a guard error or an old Python is a refusal, for an ordinary chat a warning):
  - `research` does not commit, does not publish and writes only `$UML_REPORT` and the status (`git-guard`, `publish-guard`, `scope-guard`);
  - `git-guard.py` — force-push, deleting `main`, `--no-verify`, `reset --hard origin…`, forging `refs/remotes/…` by hand (cards and publishing places are read from `origin/main`), committing `Library/ Temp/ node_modules/`, keys, `.env*` and conflict markers;
  - `dispatch-guard.py` — an agent does not call `dispatch` without the launch variables (`env -u UML_ROLE …`) and does not write through Bash into consents and verification reports (`runs/`, `asks.json`, `validation/`…);
  - `scope-guard.py` — an agent writes only in `UML_SCOPE` (writing through Bash is caught by `dispatch merge`);
  - `edit-guard.py` — the dispatcher chat writes only `PROJECT.md` and `docs/backlog.md` in `projects/**` (root settings); in connected repositories and ordinary folders a Bash command that plainly writes (`>`, `sed -i`, `rm`, `mv`…) is refused too;
  - `own-work-guard.py` — the dispatcher chat hands tasks over: for one message or wake two looks of its own (a file of a project, a web page, an MCP tool, a script), the third is refused with the way on. Looks are counted, not calls: a line that reads five files is five, whatever `dispatch` command it is joined to. Refused at once: subagents, a watcher started by hand, writing the state `dispatch` keeps, deleting a run's copy. `dispatch`, cards, backlogs, the person's rules, reports, git's state and the task file are not counted;
  - `publish-guard.py` — projects describe places and their commands (`publish.json`, ["Publishing places"](../dispatch/README.md#publishing-places)); a place is opened by the card's `publish` on `origin/main` or by the owner's consent to their own run (the dispatcher — only from that run's copy); a place without `card: true` — only a consent; a tool from `never` (`wrangler`) by hand — never, also behind `npx`/`npm` flags; a damaged description — everything is closed except reading, git and tests.
- `.claude/hooks/dispatcher-claim.py` — the root `UserPromptSubmit`, without `UML_ROLE`: the owner's request with a sentence that begins with "/dispatch", "you are the dispatcher", "now you are the dispatcher", "be the dispatcher", "take the dispatcher role" — `session_id` goes to `$UML_STATE/dispatcher.json` atomically with the line "This chat is the dispatcher…"; the request is not blocked, on an error — silently 0.
- `antigravity.py` — the same guards for Antigravity (`.agents/hooks.json` in the root): translates its calls into Claude Code's format and runs the hooks from `$UML_SETTINGS`; without `UML_ROLE` (the owner's chat) it is silent. Antigravity lets a call through when a hook fails, so for an agent any failure here is a refusal; a researcher has a list of allowed tools and folders (`UML_READS`). Test — `test_antigravity.py`.
- `subagent-model-guard.py` on Bash — launching an agent past `dispatch start` (`agent-term terminal create` with an agent, `claude -p`, `codex exec`…) by the dispatcher and agents — a refusal with the right command.
- `resources.py check [--path P]` — one line `ok:`/`warn:` (code 0) or `refuse:` (code 1): free disk (`UML_DISK_MIN_GB`=15 refusal, `UML_DISK_WARN_GB`=40 warning), one-minute load per core (`UML_LOAD_MAX`=2 refusal, `UML_LOAD_WARN`=1 warning). A threshold that is not a number — code 2. Called by `dispatch start`.
- `wake.sh` — only the root `.claude/settings.json`, `Stop` with `asyncRewake: true`, timeout 604800 (7 days), it is also the argument of `wake.sh`: `exec tools/dispatch/dispatch watch --timeout <it − 300> --hook-stdin` (the hook's stdin with `session_id`: only the chat from `$UML_STATE/dispatcher.json` keeps the watcher). Exits 0 without waiting if `UML_ROLE` or `UML_WAKE=0` is set (an ordinary chat in the hub root, not the dispatcher) or there is no executable `tools/dispatch/dispatch`.

Tests: `python3 -B -m unittest discover -s tools/agent-hooks` (`test_dispatch_hooks.py`, `test_status_hooks.py`).

## Stack and project hooks

Technology hooks — `stacks/<stack>/hooks/`, how to connect — [stacks/](../../stacks/README.md); a hook of one project — `projects/<project>/.claude/hooks/`, a hook of this workshop — `.claude/hooks/` and `hub-settings.json`. Tests lie next to the hooks.
