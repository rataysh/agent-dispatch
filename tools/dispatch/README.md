# dispatch

The hub dispatcher script: starts agents (Claude, Codex, Antigravity) in terminals (see "Where terminals live"), collects their statuses and questions for the owner, merges branches into `main` in a queue and wakes the dispatcher chat on events. Agreements — [CONTRACT.md](CONTRACT.md).

State lives outside git: the folder from `hub.json` (`UML_STATE` is stronger).

**Name and paths are in one place.** `hub.json` in the root: `name`, if needed `state` (state folder) and `copies` (folder of agents' copies, by default `~/agent-copies/<name>`; copies of earlier runs in another folder are still found by their records); without the file — the core name from `workshop.py`. Code takes them only through `workshop.py`; `python3 tools/dispatch/workshop.py` prints what is in effect.

## Commands

| Command | What it does |
| --- | --- |
| `dispatch start --project P --title T --task-file F [--role lead\|worker\|research] [--agent claude\|codex\|antigravity] [--model …] [--effort …] [--base main] [--scope <paths, comma-separated>] [--done …] [--outside "<why>"] [--show-first "<words>"]` | `tools/agent-hooks/resources.py check` → `tools/worktree/new` (fresh `origin/main` is pulled into the base; conflict or no connection — refusal) → settings (`agent-settings.json` + stack hooks `stacks/<kind>/settings.json` + `skillOverrides: off` from the card's `skills_off`) → brief `briefs/<run>.md` (template `work/_template/<role>.md` or the built-in fallback + task + paths) → `agent-term terminal create` with the agent's program (by default `claude --settings … --model opus --effort medium '<pointer to the brief>'` in `projects/P` of the copy; others — "Programs and roles" below); without `bypassPermissions` and `--add-dir` (both hang the agent on a confirmation screen) — permissions from `agent-settings.json`, the copy root and state folder — `permissions.additionalDirectories` of the settings file. Record — `runs/<run>.json`. A card with wrong fields or `--scope` as prose — refusal; `--scope` wider than the project's scope (folder and `sparse_extra`) or than the scope of the agent that starts it — refusal, the dispatcher's way around is `--outside`; a worker must have `--scope` and `--done`, overlap with a live worker of the same lead (except `work/problems`) — refusal; `workspace: main` — the lead gets the main copy on branch `wt/<run>` (busy or dirty — refusal) |
| `dispatch status [--all]` | the first line is `dispatcher: <short session_id> · since <time> · watcher: works (pid)/none`; then a line per run: project, title, the agent's state (`working/waiting/blocked/done`, `started`, `its terminal is gone` — closed or the machine restarted), `state` and `next` of the status; a merged run — while its status is `active` or the agent is working |
| `dispatch inbox` | checks statuses' `needs_owner` against `asks.json` and prints "## Waiting for you (N)" or "Nothing is waiting for you." |
| `dispatch answer <n> <text>` | passes the answer to the lead (`send`) and closes the number; `go`, `skip`, `done` expand into a clear phrase; a closed number — refusal; a full "go" on "merge…"/"publish…" records a consent in the run; for a recommendation with a condition ("first", "after", "if", "when"…) it records none and writes "no consent"; "go, merge" records it. A consent to publish is an exact place: from the owner's words, otherwise from the recommendation, otherwise from the question; a store without a track, "to beta or production", "not to production", "to the site, but tomorrow", for a store any unfamiliar word ("to production in January") — no consent, the command `approve … --to` is printed |
| `dispatch approve <run> <merge\|publish> <owner's words> [--to <where>]` | consent without a question number; the publishing place is taken from the words, unclear — refusal with a hint; `--to` against the words (refusal, postponement, another place) is not recorded. `--to` is a place name from [project descriptions](#publishing-places) or a track of a described store; the refusal lists what there is; an agent (`UML_ROLE`) is forbidden `answer`, `approve` and merge bypasses |
| `dispatch show-first <run> <owner's words>` (or `start --show-first`) | the owner asked to be shown first: `merge` waits for their "go"; after the merge the mark is removed, workers inherit it |
| `dispatch reject <run> <owner's words>` | the owner rejected the work: the run is `rejected` with the reason, its questions are closed, `merge` refuses, `recover` doesn't offer it; consents to merge and publish are withdrawn (to publish — even for a merged one); terminal and branch stay. Only a new consent (`approve <run> merge`) lifts the refusal |
| `dispatch attach <run>` | a human window into the terminal of an agent (`tools/agent-term`); Ctrl-] detaches, the agent goes on |
| `dispatch send <run> <text>` | `agent-term terminal send --terminal <handle> --text … --enter` |
| `dispatch request ["<words>"]`, `dispatch request N --started <run>\|--backlog\|--refused\|--done` | the owner's requests from the conversation: without words — the list, words — record, a number with an outcome — remove from the list; `start --request N` itself gives the outcome "started". Without an outcome for more than a day — shown in `status` and `recover`. Stored in `$UML_STATE/requests.json` |
| `dispatch stop <run>` | closes the terminal, the run is `stopped`; the copy is removed right away if that is safe, otherwise it prints why it stayed; the main copy returns to `main` if it has nothing uncommitted |
| `dispatch clean [--apply] [<run>…]` | copies and terminals of closed tasks: a list "remove / keep · reason", with `--apply` — remove. The watcher does it itself every 30 minutes, an hour after the last trace of the task. Closed — merged with status `done`, stopped, rejected, research with a report, `nothing_to_ship`; with a question to the owner or a working worker — not closed. What may be deleted is decided by [worktree-gc](../worktree-gc/README.md); what is left and why — in `recover` |
| `dispatch merge [<run>] [--no-checks] [--approved "<words>"] [--outside "<why>"] [--new-checks "<why>"] [--not-secret <code> "<why>"]…` (without a number — `$UML_RUN`, so a lead calls it from its copy) | queue lock → copy clean → branch on top of `origin/main`: `rebase`, and if it has merges (the lead merged main itself and rebuilt `dist/`) — the same file tree as one commit; conflict — refusal, the branch is as before → gates (below) → `checks` from `PROJECT.md` in the project folder (red — refusal) → `push origin HEAD:main`, that one commit without tags → fast-forward `main` in the checkout where it is checked out (`git worktree list`). That is the person's folder: a file git does not have there (an ignored one too) or an edit in the way stops it, and the answer says "The work is sent" and "NOT updated" apart ([main_copy.py](main_copy.py)) |
| `dispatch watch [--timeout 3300] [--interval 20] [--hook-stdin]` | the body of the `Stop` hook with `asyncRewake`: one watcher (lock; a second one exits with code 0), poll every 20 s; with `--hook-stdin` — only the chat from `dispatcher.json` (see "Who is the dispatcher"); an event → stderr and code 2; 60 s before the timeout (7 days, set in `.claude/settings.json`) — "I am alive" and code 2 |
| `dispatch recover` | checks `runs/` against the terminals: lost (no terminal), undelivered (`state: done`, `shipped: none`, without `nothing_to_ship`; with an open question — "waiting for the owner's answer", not `merge`), not started, a live terminal of a copy under another handle, uncleaned copies of closed tasks with the reason |
| `dispatch backlog [project]` | "what is in the backlog", "what is next": items of `docs/backlog.md` of the hub and all projects by section, one line per item; without a file — "no backlog"; another project of a sparse copy is read from git. Read only. "Add it to the backlog" — an item in `projects/<project>/docs/backlog.md` (for the hub — `docs/backlog.md`) |

An error is text in stderr and code 1.

## Programs and roles

The record in `runs/`, `status`, `inbox`, `send`, `answer`, `stop`, `recover` and events are the same for all. Commands and permissions — [agents.py](agents.py).

| `--agent` | By default | What limits it |
| --- | --- | --- |
| `claude` | `opus`, `medium` | all hub guards (`agent-settings.json`) |
| `codex` | `gpt-6.3-astra`, `low` | the Codex sandbox without windows (`--ask-for-approval never`): writes to its copy, status, plan or report and git folders for the commit; no network in commands. No hub guards: Codex runs hooks only after the owner trusts them by hand |
| `antigravity` | `gemini-4-neon-high` (effort is in the model name) | `auto` mode with a sandbox, settings for one launch (`--settings`), `git push` and `sudo` forbidden; hub guards — through `.agents/hooks.json` → [antigravity.py](../agent-hooks/antigravity.py). A researcher — not `auto`, see below |

- Full access (YOLO, `--dangerously-*`, bypass) is used by none of them. A risky command outside the sandbox in Antigravity may open a window — the watcher reports `waiting` with the window's text.
- Codex and Antigravity commit to their branch, the dispatcher merges: `dispatch merge <run>`; the scope is checked there too.
- `--role research` — research, opinion, review: reads the repository and the network, writes only `reports/<run>.md` and the status; does not accept `--scope` and `--outside`, `merge` refuses it. In Claude and Antigravity guards hold this, in Codex writing to the copy is possible, but the copy is disposable and is not merged.
- A researcher of Antigravity: every command runs in the sandbox and without network, a request to leave it is refused; it sees its copy, its brief, report and status, but not other agents' reports; a tool that is not on the list in `antigravity.py` is refused; a guard that fails or is late refuses. Temporary folders of the machine are open to it, as to every sandbox.
- Starting an agent past `start` (`agent-term terminal create` with an agent, `claude -p`, `codex exec`…) by the dispatcher and agents is rejected by `subagent-model-guard`; it does not touch ordinary chats.

## Merge gates

A run rejected by the owner and a `done` status with `nothing_to_ship` are not merged at all; a rejection that arrives during the checks stops the push.

Fields are taken from the card on `origin/main` — a branch cannot loosen its own card; `checks` too: a branch that changed the command is refused, the new one is accepted by the dispatcher with `--new-checks "<why>"`. The card in main is unreadable or damaged (no header, an unclear or repeated line, a wrong value), or the project is in main but has no card — refusal; a hub task or a direct push fixes it. The project is not in main yet — the card from the branch. Cards changed by the branch are checked the same way.

1. Verified work merges without consent. The exception is the run's `show_first` ("show me first"): `answer N go`, `approve` or `--approved` is needed.
2. Scope: the branch's files are only from the run's scope (`--scope`, by default the project folder and `sparse_extra`, without `sparse_read`; the hub — everything), and no wider than the card in main unless the run has `--outside`, plus `work/problems/`; otherwise refusal, the dispatcher's way around is `--outside "<why>"`: it is for files only, all other gates stay. The description of publishing places and `repos.json` pass only when the reason names each of them.
3. `validate: true` — `validation/<run>.md` with `commit:` and `PASS` on these same changes (a clean rebase does not change them).
4. `tools/repo-hygiene/check.py --base origin/main --merge` — code 0. The check itself is taken from `origin/main`, not from the branch.
5. Secrets: no commit of the branch has a key or a file with keys, even if the next commit removed it (`secret_search.py`; the push would send both). Read are the added lines of every commit, resolved conflicts and commit messages included; a binary file is judged by its name only. A false alarm — `--not-secret <code> "<why>"` with the code from the refusal, for each finding apart: the same value in another file, or another value, is a new finding. For good — a line in `.claude/hooks/secret-guard.allow`; it counts when `origin/main` has it, a branch does not excuse itself. No other flag skips the search.

## Projects from other repositories

A project can live in its own repository. A line in `repos.json` of the workshop root turns this on (format and fields — [repos.py](repos.py)); no line — everything is as for `projects/<name>`. The list is read from `origin/main`, the line is stronger than the folder `projects/<name>`.

- **Copy** — a sparse copy of the workshop, and inside `repos/<repository>/` a copy of the project repository on the same branch `wt/<run>` and the neighbours from `read` without a branch. In a workshop the agent starts at the root of the workshop copy: rules, skills and guards come from there; the project's own skills are linked into `.claude/skills` of the copy (the workshop's skill of the same name wins; a guest's repository gives none); the other repository's `.claude/settings.json` has no effect. Installed as a plugin, it starts inside `repos/<repository>/` (Antigravity — at the root): that repository's `.claude/settings.json`, hooks and MCP servers do work there, only `disableAllHooks` is overridden. Stack hooks — from the workshop's `stacks/<kind>`.
- **Trust.** `start` refuses until the owner themselves has opened the repository's main copy in Claude Code and answered "Yes, I trust this folder". The dispatcher only reads this record.
- **Card** — `<folder>/PROJECT.md` from `origin/main` of its repository; missing or damaged — the project is closed. `sparse_*` paths are from the root of its repository and don't go outside it. `publish` opens only places also named in the `repos.json` line; place descriptions and guards are always the workshop's. `workspace: main` is not allowed.
- **Scope** — paths from the copy root: `repos/<repository>/<folder>`; even `--outside` does not lead out of the repository. Commit — only in it; `git push` — not at all, your own branch neither: it would be before the search for secrets, only `dispatch merge` sends. `gh` — to look, not to merge; helpers — only in the same repository. The hook catches mistakes, not intent: the real protection of `main` is a branch rule on the server.
- **Merge** — its own queue per repository. Rebase, gates, `checks` and push to `main` — as for an ordinary project. Where we may not merge ourselves — a line with `"guest": true` (below).
- **Guest** (`"guest": true`, if needed `main` and `branch`) — someone else's working repository: the card and `docs/` lie in the workshop, nothing of ours is added to it. `merge` passes the same gates and sends one branch `<branch><run>` to its `origin`; it doesn't touch `main`, doesn't force-push, a human opens the pull request by the printed link. Only Claude sees the code until the line has `agents`.
- **Tidiness.** `"hygiene": false` — gate 4 is not for this repository; `connect --own` writes it, since a person's repository does not live by the workshop's rules. No field — the gate works, so a list from before loses nothing. Secrets, scope and `checks` are looked at always.
- **Address.** A `url` with a password, a token or a name before `@` (ssh aside) is refused before it is copied anywhere, and is not shown in errors ([address.py](address.py)). Any parameter (`?…`, `#…`, `;…`) counts as a key, whatever its name.
- **A run remembers its repository**: the line is gone or is about another one — merge and publishing are closed, it will not get into the workshop.

Moving a project: the repository with its history, `PROJECT.md`, `CLAUDE.md` and `docs/backlog.md` → the main copy on the machine and the owner's trust → card paths and `checks` for the new root → `folder` of its places in `publish.json` (part of the script path) → finish the project's old runs → a line in `repos.json` → a trial task → remove `projects/<name>`.

## Projects that are ordinary folders

A line in `folders` of `repos.json` (`{"notes": {"path": "~/notes"}}`): a folder without git, or git without a server ([plain.py](plain.py)). The card is `projects/<name>/PROJECT.md` of the workshop. The agent works in the folder itself, so one at a time and without workers; `git push` and what `gh` changes on a server are refused to it. Researchers of Codex and Antigravity read a disposable copy, `<worktree>/repos/<project>`, so several may read at once, also next to a lead; `clean` removes it without looking for work in it. For Codex the folders of other agents' reports, statuses and chats are closed, and its question about an untrusted folder gets the answer "Open restricted": it grants and saves nothing. Antigravity in an installed plugin starts only as a researcher. Before it starts, the folder is copied to `<state>/snapshots/<run>`; the last 5 are kept. `dispatch merge` runs `checks` and accepts the result where it lies. `dispatch undo <run>` lists what has changed since the snapshot and ends with a code of this list; `--apply <code>` brings back exactly that and compares file by file ([undo.py](undo.py)). Another folder at that path, a link or any change since the list is a refusal. What was undone is kept next to the snapshot until a person deletes it.

## Installed as a plugin

The tool, the person's own and the projects are apart; [engine.py](engine.py) says how the first two make the engine `<state>/core`, which the rest of the code sees as an ordinary workshop. It is a local git repository whose `origin` is itself, so the personal has no address to leave to. The personal folder is found by the chat's own folder, and its `hub.json` may name the state and the copies ([personal.py](personal.py)); variables of the environment are stronger. A `hub.json` can come with anyone's repository, so it counts only when its `state` is right in `~/.local/state` and already knows the folder as its own. To begin with a new folder, appoint the dispatcher there once in a chat started as `AGENT_DISPATCH_HOME=<folder> claude`.

| Command | What it does |
| --- | --- |
| `dispatch connect <folder> [--name N] [--own] [--checks "<command>"]` | writes the project's line and card into the personal folder. A repository with a server — as a guest, `--own` — merge straight into its main branch, the card is in that repository, `--checks` is refused; otherwise an ordinary folder. The project itself is not touched |
| `dispatch off`, `dispatch on` | the switch ([switch.py](switch.py)): off — no starts, messages, answers, consents, connects, merges and `undo --apply` (a merge asks again right before the push, a start and a message right before the terminal; `off` waits for one that has begun, up to 40 seconds), the watcher leaves, the hooks of the dispatcher's chat are silent; agents that work keep their guards and finish |

The personal folder may also hold `stacks/<kind>/`, `hooks/`, `skills/<name>/`, `hub-settings.json` and `hub.json` (only `words` and `places`): that is how a whole workshop moves in. On the first run a folder already at the usual place is not taken, code from it would run: the next free name is, unless the person names the folder. The engine is made again when the version or the build differs. A file of the tool with the same name wins.

The trust question is asked of the program that will work: Claude Code or Codex ([trust.py](trust.py)).

## Questions for the owner

The status's `needs_owner`: `<what to decide> · <options> · <recommendation>` → `**7** · decide · <project>: <what> → go 7: <recommendation>`. A step only the owner can take: `do: <step>` → `**8** · do · <project>: <step>`. The number is permanent and not reused; a question of a finished run (merged, done…) stays until `answer` closes it (the terminal is already gone — the number closes, `answer` writes "not delivered"); "withdrawn" — only if `needs_owner` in the read status became different (no status file is not a change); the same question of the same run gets a number once: withdrawn and returned — under the old number, answered is not reopened until the status changes; it changed and the lead asked the same again — a new number.

## Watcher event

A change of an agent's state to `done/waiting/blocked`, a new number in "Waiting for you" (that the dispatcher has not yet seen in `inbox`), a vanished terminal, no agent in a live terminal for 3 minutes (did not start or closed; with `state: done` in the status — an ordinary finish), "silent for N min" (the agent is `working`, but for 12 minutes there are neither agent events nor a status write; `UML_SILENT_MIN`), the terminals not answering 3 polls in a row. A question of a working lead waits for the end of its turn, to arrive together with it as one event: up to 2 minutes with `state: active`, up to 10 with the others. For `waiting/blocked` the reason is the window text from the terminal screen. What was reported is remembered in `watch-seen.json`, it will not wake a second time; after `send`/`answer` the end of the new turn is an event again. A merged run is watched while it goes on (status `active` or the agent is working) and until the end of that turn; the status stayed `active` but the work is over — `dispatch stop`.

## Who is the dispatcher

The owner appoints it: a request with a sentence that begins with "/dispatch", "you are the dispatcher", "now you are the dispatcher", "be the dispatcher" or "take the dispatcher role" (case does not matter) — the `UserPromptSubmit` hook `.claude/hooks/dispatcher-claim.py` writes the chat's `session_id` to `$UML_STATE/dispatcher.json` and shows "This chat is the dispatcher…". The request is not blocked, the `/dispatch` skill starts. Another chat's watcher sees the change in ~1 s and silently exits 0, releasing the lock; the new chat's watcher starts after its turn (waits for the lock up to 30 s). A chat not from `dispatcher.json` holds no watcher; no file — no watcher either. Consents (`answer`, `approve`, `reject`, bypasses of `merge` and `start`) are accepted only from this chat or from a human's terminal; an agent is given away by any of the variables `UML_ROLE`, `UML_RUN`, `UML_STATUS`, `UML_BRIEF`. This is protection from a mistake, not from intent: there is one user on the machine. Without `--hook-stdin` (a manual start) there is no check.

## Brief template

In `work/_template/lead.md`, `worker.md` and `research.md` one set of marks is filled in (case does not matter): `{{run}}`, `{{role}}`, `{{project}}`, `{{title}}`, `{{task}}`, `{{status}}`, `{{brief}}`, `{{branch}}`, `{{worktree}}`, `{{scope}}`, `{{done}}`, `{{report}}`. An unknown mark — `start` refuses. `{{scope}}` and `{{done}}` come from `--scope`/`--done` (for a lead by default the project folder and "the task's criterion is proven"). No `{{task}}` in the template — the script appends the "Task" section; it always appends the "Paths" section. The hub card (`--project hub`) — `PROJECT.md` in the root.

## Publishing places

The core knows no place: a project describes them in its `publish.json`, and the list of files is the `places` key in `hub.json`. Descriptions are read from `origin/main`: a lead cannot loosen them by a branch, and merging such an edit is closed to a project lead (`--outside` — the dispatcher). No `origin/main`, a file is named but gone, doesn't parse or has an unknown field — agents are closed to everything except reading, editing files, git and tests; `never` of the surviving descriptions applies even then. A known publishing tool (`wrangler`, `vercel`, `netlify`, `firebase`) that nobody described is closed. So is a command of npm, pnpm, yarn, bun or npx with publish, deploy or release in it, a script's name included, unless it is on the short list of safe ones (`package_commands.py`: reading, installing, tests, a real `--dry-run`) or its script has an `npm` line in a description; when it is not clear what runs, it is closed too. This is a guard against a mistake, not a security border. A command that is in neither the descriptions nor this list (`cargo publish`, `docker push`, `make deploy`, a script with another name) the hook does not recognise: a new way to publish begins with a description.

```json
{"places": {"site": {"title": "games site", "phrase": "to the site", "words": "site|website", "card": true,
                     "commands": [{"npm": "site", "unless": ["--dry-run"]}]}},
 "families": {"play": {"title": "Google Play", "phrase": "to Google Play, track", "words": "google\\s+play", "within": "google\\s+play",
                       "commands": [{"script": "play_upload.py", "option": "--track", "default": "internal"}]}},
 "never": [{"tool": "wrangler", "reads": ["whoami"], "why": "the site — only `npm run site`"}]}
```

- Place: `title`, `phrase` (how to name it in a question), `words` (an expression: the owner's words). No `card: true` — the card will not open it, only a consent.
- Speech refinements: `where` — the form "in the admin panel" (not where to, but where); `object` — you can "update the site"; `do_after` — "the site can be published"; `sure` — a word that by itself means sending; `thing` — a place that can itself be cargo ("the admin panel to the site" is unclear); `also: {kind, words, say}` — for a project of this kind the words `words` mean `say` ("prod" of a web project is the site).
- The `play` family is a store with tracks: places `play-<track>`. The card does not open them, the consent is only exact and without unfamiliar words; `within` is the name before the track.
- Command: `npm` (script name) or `script` (file name); `unless` — with these words it is not publishing, `needs` — only with it, `word` — a subcommand, `folder` — part of the path, `option` and `default` — where the track comes from.
- `never`: `tool` is not called by hand (`reads` — what is allowed); `request` (with `host`), `code`, `table` — going around the project's own command, closed in any chat.

## Words of consent

The words by which code recognises consent, refusal, conditions and roles. English words are in `tools/dispatch/words/en.json`.

### Other languages

Another language is your own JSON file with the same keys as `en.json` (any of them), plus:

- `letters` — the letters of the script, for a regular expression character class;
- `old` — old spellings of question kinds in earlier records, mapped to the current ones.

Put its path in `hub.json`: `"words": ["<path>"]`. Consents read the files from `origin/main`, so a branch cannot loosen them. A word nobody described opens nothing: the command asks for a short phrase instead. Two lists save such repeats: `work` — ordinary words of your projects in leads' questions, `compound` — words after a place that make it something else ("site footer" is not the site). Format details — [speech.py](speech.py).

## Where terminals live

In the workshop's own host, [agent-term](../agent-term/README.md), folder `<state>/terms`: no app and no window are needed. The program is built by the first launch or by `python3 tools/dispatch/terminals.py build`. Handles start with `own_`; a run with another handle was started by an earlier version: its terminal counts as gone, `stop` and the cleanup still close it and remove its copy. A restart of the machine ends all terminals: `status` and `recover` say so, the watcher reports it once; the copies and branches stay. `terminals` in `hub.json` is left from earlier versions: `own` changes nothing, any other value is an error.

## Shared agreements in code

`agents.py` — the agent's program, model and permissions; `policy.py` — the card from main, consents, scope; `gates.py` — independent verification and hygiene; `repos.py` — projects from other repositories; `reports.py` — the agent's report and its last message in one file; `places.py` — descriptions of publishing places; `targets.py` — the place from the owner's words; `launch.py` — scope and workers at launch; `main_copy.py` — a lead in the main copy; `fresh.py` — fresh main into the copy's base (also called by `tools/worktree`). `cards.py` — `parse_card` (the `PROJECT.md` header: comments after ` #`, quotes, lists inline and as a block) and run states from `run-states.json`; `tools/worktree` and `tools/worktree-gc` import them too; there is also `run_waits` — whether a task is closed. `cleanup.py` — cleanup of closed ones. `wishes.py` — the owner's requests without an outcome. `onto_main.py` — a branch on top of fresh main. `terminals.py` — the terminal host: the build, the hooks of state.

## Checks

`python3 -m unittest discover tools/dispatch` — the terminals and other agents' scripts are replaced by a fake, `merge` runs on a temporary git repository. Files: `dispatch` (CLI), `dispatch_core.py` (logic), `cards.py` and `run-states.json` (shared with worktree), `policy.py`, `main_copy.py`, `fresh.py`, `backlog.py` (backlog parsing); tests — `test_dispatch.py`, `test_gates.py` (launch, gates, silence), `test_show_first.py` (merging without consent and "show me first"), `test_reopened.py` (a merged run goes on, a repeated `done`, a second merge), `test_policy.py` (cards, consents, PASS), `test_places.py` (place descriptions), `test_targets.py` (places from words); places and projects in tests are invented (`testdata/demo.py`), `test_launch.py` (scope and workers), `test_publish_way.py` (the whole path "question or words → consent → command through the hook"), `test_audit.py` (conditional "go", refusal, the whole path through the CLI), `test_wakeups.py` (wakes), `test_cleanup.py` (cleanup of closed tasks), `test_wishes.py` (requests), `test_onto_main.py` (a conflict in a build), `test_local_folder.py` (what git does not have in the person's folder stays), `test_backlog.py` (backlogs), `test_terminals.py` (your own terminal host, the real one), `test_agents.py` (programs, the researcher, finishing without the agent's own state).
