---
name: script-failure-fix
description: "When a repository script (tools/**, a project's tools and build scripts, .claude/hooks) fails by its own bug — traceback, wrong parsing, false success — delegate one subagent: red test, fix, whole suite green. Use it the moment a repo script crashes, prints PASS when the result is broken (or FAIL when it isn't), misreads a valid file, or a hook blocks by mistake — before any workaround and instead of redoing the script's steps by hand. Use it for the same request in any language. Not for input or environment failures."
---

# script-failure-fix — script bug → red test → fix → green

Every repository script (top-level `tools/**`, a project's `tools/`, agent scripts and art recipes, `.claude/hooks`) is covered by tests, and agents rely on its output as evidence. So when a script is wrong, the fix is a regression test plus a fix — not a silent workaround, which would leave the bug for the next agent and turn a hand-made result into fake evidence. You don't fix it yourself: one fresh subagent does, so your own task keeps its context. Speak to the owner in their language.

## Is it the script's fault?

Use this skill only when the script is wrong, not the world:

| Script bug → this skill | Not a script bug → handle normally |
| --- | --- |
| traceback / unhandled exception inside the script | the script correctly reports a real problem (red test, file > 300 lines, missing evidence) |
| exit 0 while the real result is a failure, or the reverse | missing tool, no network, expired auth (`rclone` token, an engine licence) |
| wrong parsing of a valid input or output format | invalid input the script rejects with a clear message |
| wrong path, root or version arithmetic | the engine itself hangs (report the launcher's diagnosis) |

If unsure, look at the script source for 2 minutes; still unsure → treat it as a script bug (a needless test is cheaper than a missed bug).

## Procedure

1. **Record** the failure in `work/problems/<YYYY-MM-DD>-<role>-<short>.md` with a "Protection" line (the regression test) and `protection_state: open`, after the fix `done <test file>`. Write the command, script path, exit code, the last ~20 lines of output, and why it is the script's fault.

2. **Delegate** to one fresh subagent: Claude `Agent`, `subagent_type: "general-purpose"`, `isolation: "worktree"` unless the script needs the main checkout. Pass `model: "opus"` explicitly, or `model: "sonnet"` when the bug is local and obvious (per CLAUDE.md). Give it this brief and nothing more, so it fixes the bug and doesn't wander:
   - the script path, the exact failing command and output from step 1;
   - the script's test file — create it next to the script if missing: `tools/<name>/test_<name>.py`, `tools/<name>/test.sh`, `*.test.mjs` for a web project, or the engine's test kind per the project's rules;
   - the order of work:
     - **(a)** write a test that reproduces this failure from a minimal fixture and show it **red**;
     - **(b)** make the smallest fix in the script;
     - **(c)** show the new test **green** and the script's whole test suite green;
     - **(d)** rerun the original command if it is safe and cheap;
     - **(e)** one commit `fix(<tool>): <bug>` containing test + fix; report ≤ 15 lines with the red and green outputs and the commit hash;
   - scope: don't change the script's behaviour beyond the bug and don't touch other scripts.

3. **Meanwhile** continue your own task only if it doesn't need the script; otherwise wait for the report. Don't execute the script's steps by hand as a substitute and call the result verified — the script exists precisely so that this result is checked the same way every time.

4. **After the report**: rerun the original command; on success continue. A second failure of the same script with a different cause repeats this skill once; a third goes to the owner as a blocker.

## What the fix must satisfy

- **Red before green is the evidence**: a test that never failed proves nothing about this bug.
- **One bug, one test, one commit.** Fixtures are small files in the tool's `testdata/` or built inside the test — not real build outputs, secrets or engine caches, which are huge, private or unreproducible.
- A script without tests that fails gets its first tests in the same fix: at least the bug case and one happy path.
- The fix subagent obeys the usual limits: ≤ 300 lines per file, no engine run unless the bug needs it.

The engine run, the main checkout and the test kind follow the rules of the project's stack (`stacks/<stack>/CLAUDE.md`).
