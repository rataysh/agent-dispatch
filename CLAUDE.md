# Workshop of Claude Code agents

The owner sets goals and checks the result, agents do the work. Here is what is common to all projects; a project's rules are in its folder `projects/<project>/`: `PROJECT.md` (card: strictness, checks, publishing) and `CLAUDE.md`. Between them is the stack, the rules of one technology: `stacks/<stack>/`. They add to these laws, never loosen them.

**Map:** [install](README.md) · [projects](projects/README.md) · [stacks](stacks/README.md) · [work](work/CLAUDE.md) · [documents](docs/CLAUDE.md) · [tools](tools/README.md). `tools/`, `docs/`, `work/` and every project have their own `CLAUDE.md`.

## How work goes

The owner's task → **dispatcher** (skill `dispatch`) → the project's **lead** in its own copy ([brief](work/_template/lead.md)) → when needed **workers** ([brief](work/_template/worker.md)). A question, an analysis and a small change need no dispatcher: an ordinary chat. The dispatcher only hands over. Feedback on a result is a new task, the old one does not grow.

## Laws (the rest is held by hooks and `dispatch merge`)

- Product decisions — the owner, engineering — the agent. The owner's decision is only their explicit choice or words, with a date; a choice you made yourself is written down as an "assumption".
- A question — only about something expensive or irreversible and with a recommendation; decide the rest yourself and tell afterwards. Publish outward only to the places in the card's `publish`; anything else — on the owner's direct word.
- A check's status is **passed / error / not verified**, with evidence. A build is not behaviour, a plan is not work.
- A test — for a bug (fails before the fix) and for logic rules, not to raise the test count. A repository script failed because of its own bug — skill `script-failure-fix`, no workaround.
- A problem (≥ 10 minutes, rework, a false assumption) — at once a file in `work/problems/` with the fields "Protection" and `protection_state` (done, open or impossible; the open ones are in `dispatch backlog`); what a hook, a script or a test can hold is held by it, with a test; a rule in words only where code cannot check, and it says why.
- What is outdated is deleted, history is in git. Verified work — commit, push and merge into `main` without asking the owner; don't bypass hooks, don't touch what is not yours.

## Communication

Answer in the person's language, starting with the result and how to check it; fact, assumption and recommendation are kept apart. A report: **Done** · **Not done** · **Next**, 1–3 items each, plain words.

## Subagent models

Name the model explicitly in every launch, `effort` is `medium`, higher only on the owner's word. By default Opus; mechanical work (documents, search, renaming, config) — Sonnet is allowed. Logic, architecture, verification and review — Opus.
