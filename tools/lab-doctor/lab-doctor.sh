#!/usr/bin/env bash
# lab-doctor — read-only check of what THIS machine can do for the hub (≈ 2 min: it runs the tests of the guards).
# Prints one line per capability: ok / missing / unknown. Never changes anything.
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
get() { if [ "$(uname -s)" = Darwin ]; then echo "brew install $1"; else echo "install $1 with the package manager of this system"; fi; }
say() { printf '%-25s %-8s %s\n' "$1" "$2" "$3"; }

if command -v claude >/dev/null 2>&1; then say claude ok "$(claude --version 2>/dev/null | head -1)"; else say claude missing "Claude Code: code.claude.com"; fi
ORCA="${ORCA_BIN:-/Applications/Orca.app/Contents/Resources/bin/orca}"
TERMS="$ROOT/tools/dispatch/terminals.py"
if [ "$(python3 -B "$TERMS" kind 2>/dev/null)" = own ]; then  # its own terminal host needs no Orca
  if BUILT=$(python3 -B "$TERMS" check 2>/dev/null); then say agent-term ok "$BUILT"; else say agent-term missing "$BUILT"; fi
elif [ -x "$ORCA" ]; then say orca ok "$ORCA"; else say orca missing "agents work in its terminals; another place — ORCA_BIN"; fi
if command -v gh >/dev/null 2>&1; then say gh ok "$(gh auth status 2>&1 | grep -m1 'Logged in' | sed 's/^ *//')"; else say gh missing "$(get gh)"; fi
if ! command -v python3 >/dev/null 2>&1; then say python3 missing "$(get python)"
elif python3 -c 'import sys, tarfile; sys.exit(sys.version_info < (3, 10) or not hasattr(tarfile, "data_filter"))'; then say python3 ok "$(python3 --version 2>&1)"
else say python3 error "$(python3 --version 2>&1), 3.12 is needed: on an old one the guards deny agents everything; $(get python)"; fi
if python3 -B "$ROOT/tools/agent-hooks/test_hooks.py" > /dev/null 2>&1; then
  say hook-contracts ok "Claude: secret denial, git guard, broken input (offline fixtures)"
else
  say hook-contracts error "python3 -B tools/agent-hooks/test_hooks.py"
fi
if python3 -B -m unittest discover -s "$ROOT/.claude/hooks" -p 'test_*.py' > /dev/null 2>&1; then
  say hook-guards ok ".claude/hooks/test_*.py"
else
  say hook-guards error "python3 -B -m unittest discover -s .claude/hooks -p 'test_*.py'"
fi
for s in dispatch retro script-failure-fix; do
  [ -f "$ROOT/.claude/skills/$s/SKILL.md" ] && say "skill $s" ok "" || say "skill $s" missing ".claude/skills/$s/SKILL.md"
done
# What a technology needs: stacks/<stack>/doctor.sh prints lines of the same form.
export ROOT
export -f say
for d in "$ROOT"/stacks/*/doctor.sh; do
  [ -f "$d" ] && bash "$d"
done
DF=$(df -h "$ROOT" 2>/dev/null | awk 'NR==2{print $4}')
say disk-free info "$DF"
if WT=$(python3 "$ROOT/tools/worktree-gc/worktree_gc.py" --summary --repo "$ROOT" 2>/dev/null); then
  say worktrees info "$WT (tools/worktree-gc)"
else
  say worktrees unknown "python3 tools/worktree-gc/worktree_gc.py"
fi
