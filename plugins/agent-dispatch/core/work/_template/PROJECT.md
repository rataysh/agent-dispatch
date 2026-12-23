---
# Project card for the dispatcher: copied to projects/<project>/PROJECT.md. The dispatcher reads only it, not the rules or the code.
kind: web            # project type: a folder name in stacks/ (the stack's rules and hooks), research, hub or your own word if there is no stack
strictness: draft    # draft — a trial, speed | prototype — merges without a validator | strict — no relaxations
validate: false      # true — dispatch merge requires PASS of an independent check (a fresh subagent) on these same changes; mandatory with strict
publish: none        # what the lead publishes itself: none | [<place>, …] from publish.json descriptions with card: true; the rest — after "go" (publish-guard hook)
checks: "python3 -m unittest discover tools"   # check command before a merge; dispatch merge refuses if it is red
reviewer: codex           # model for a review by another family — only when the owner asks: none | codex | antigravity
skills_off: []       # hub skills this project does not need: turned off for its agents (skillOverrides: off)
workspace: light     # light — a sparse copy; main — the lead works in the main copy, one per machine (the engine needs its generated folders)
sparse_extra: []     # folders beyond the standard ones for the sparse copy (root, .claude, tools, work, docs, projects/<project>, stacks/<kind>)
---

# <Project> — <one line: what it is and for whom>

<!-- The text below is no more than 20 lines. Only what the dispatcher needs to set tasks and answer the lead. -->

**What it is:** <2–3 lines: what type it is, where it lives (site, store), current stage>.

**Done means:** <how a result is proven: tests, a link to the site, a file, a screenshot>.

**Never:** <the project's bans: e.g. touching users' saved data, publishing without the owner>. A site, a store and ads appear for a project only on the owner's word.

**Owner's decisions:** <date — decision, one line; none — remove the section>.

**Escalate:** <what in this project the owner always decides beyond the common narrow list; none — "only the common list">.

**Project rules:** this folder's `CLAUDE.md` (read by the lead, not the dispatcher).
