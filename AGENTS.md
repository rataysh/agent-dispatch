# AGENTS — for Codex

The workshop's common rules are in [CLAUDE.md](CLAUDE.md), read it. The person asked to install this — [INSTALL.md](INSTALL.md).

If the variable `UML_ROLE` is set, you are a launched agent: do your task from `$UML_BRIEF`, the rest here is not about you.

## Dispatcher

The person writes "you are the dispatcher" or `/dispatch` — read `.claude/skills/dispatch/SKILL.md` in full and work by it. Differences from Claude Code:

- **The command** is always exactly `tools/dispatch/dispatch …` from the root of this folder, as a separate call, without `>`, `$(…)` or variables in front: so the person's permission for it keeps working. The sandbox does not let it start agents, so ask to run it outside the sandbox. Don't work around a refusal, don't change permissions or settings yourself.
- **The chat will not wake up by itself** when an agent finishes (that works only in the installed plugin). After a launch wait: `tools/dispatch/dispatch watch --timeout 900` ends with code 2 both when something happened (the event text) and when the time is up ("I am alive", no events) — neither is an error; then `tools/dispatch/dispatch inbox`. Nothing for 15 minutes — end the turn and say: "write 'what is new?' when you are back". On "what is new?" — `status` and `inbox`.
- **There are no guards in this chat**: nobody will stop a force-push, a key written to a file, a publish or an edit of project code. Don't do this yourself. Claude agents that were launched keep their guards, the `dispatch merge` gates apply to all.
- "dispatcher: not named" in `status` is normal. Two dispatchers at once, here and in Claude Code, are not needed.
