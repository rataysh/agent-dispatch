# Stacks — what is common to projects on one technology

Three levels: **workshop** (process, dispatcher, hooks for all) → **stack** (rules, skills, agents and hooks of a technology) → **project** (only its own). There are no stacks here yet: they are created with the first project, no empty folders ahead of time.

## How a project gets a stack

`kind` in `projects/<project>/PROJECT.md` names the stack, `tools/stack/stack link <project>` puts links into the project's `.claude/`: settings with hooks, skills, agents. The rules (`stacks/<stack>/CLAUDE.md`) are fed by the `rules.py` hook at session start and to every subagent: importing a file outside the project folder would open a confirmation screen on which the agent gets stuck.

`hook.sh` runs a stack hook and silently skips it if the file is missing: a broken hook does not stop a chat.

## A new stack

1. `stacks/<name>/CLAUDE.md`: the first line `# stacks/<name> — <what it is>`, no longer than 40 lines; only what every project of the stack needs.
2. `stacks/<name>/settings.json`: on `SessionStart` and `SubagentStart` the command `sh "$CLAUDE_PROJECT_DIR/../../stacks/hook.sh" rules.py <name>`. Own hooks go to `stacks/<name>/hooks/` with tests, run through `hook.sh`.
3. `skills/<skill>/SKILL.md` and `agents/<agent>.md` — when they appear.
4. Optional: `stack.json` — generated folders, cache, a mark for copies ([format](../tools/stack/README.md)); `doctor.sh` — what the technology expects from the machine ([lab-doctor](../tools/lab-doctor/README.md)).
5. In the project's `PROJECT.md` `kind: <name>`, then `tools/stack/stack link <project>` and `tools/stack/stack check`.
