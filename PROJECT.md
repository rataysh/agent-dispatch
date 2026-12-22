---
kind: hub                 # the workshop itself: rules, hooks, tools, dispatcher
strictness: prototype
validate: false
publish: none
checks: ls .claude/hooks/test_*.py stacks/*/hooks/test_*.py stacks/*/tools/test_*.py tools/*/test_*.py 2>/dev/null | xargs -P 5 -n 1 sh -c 'o=$(python3 -B -m unittest discover -s $(dirname $0) -p $(basename $0) 2>&1) || { echo "== $0"; echo "$o" | tail -12; exit 1; }' && true   # all tests of hooks and tools, one file per process
reviewer: codex
skills_off: []
sparse_extra: []
---

# Workshop — rules, hooks, tools and the dispatcher of all projects

**What it is:** dispatcher → project lead → worker. Here is what is common to all; project code is in `projects/`.

**Done means:** tests of hooks and tools are green, `repo-hygiene` without errors, a new rule is held by code, not memory.

**Never:** change project rules from a workshop task; bypass hooks; carry over an owner's decision without a date.

**Escalate:** a change of process that the owner would notice; deleting documents with the owner's decisions.

**Rules:** the root `CLAUDE.md`.
