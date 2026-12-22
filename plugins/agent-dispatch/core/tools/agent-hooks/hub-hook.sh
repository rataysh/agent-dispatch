#!/bin/sh
# Runs a hub hook .claude/hooks/<name> for an agent started with `claude --settings tools/dispatch/agent-settings.json`.
# Usage: hub-hook.sh <name.py>   (stdin is passed through)
# A session in projects/<project> does not load the hub's .claude/settings.json, so agent-settings.json
# registers the shared guards again. A session in the hub root loads both files: there this exits 0 for a hook the root
# settings run, so the guard runs once, not twice. Settings of any other folder switch nothing off: an agent may write them.
# A guard (*-guard.py) that did not start denies the call (exit 2): any other code would let it through.
# UML_ALL_HOOKS=1 (antigravity.py): that agent loads no .claude/settings.json, every guard runs.
name=${1:?hook name}
failed() {
  echo "[$name] $1" >&2
  case $name in *-guard.py) exit 2 ;; *) exit 0 ;; esac
}
hub=$(cd "$(dirname "$0")/../.." && pwd -P) || failed "the workshop folder is not found, the call is denied"
proj=$(cd "${CLAUDE_PROJECT_DIR:-$PWD}" 2>/dev/null && pwd -P)
if [ -z "${UML_ALL_HOOKS:-}" ] && [ "$proj" = "$hub" ] && grep -q "/.claude/hooks/$name" "$hub/.claude/settings.json" 2>/dev/null; then
  exit 0
fi
python3 -B "$hub/.claude/hooks/$name"
code=$?
case $code in 0|2) exit $code ;; esac
failed "the guard did not start (code $code), so the call is denied: python3 3.10 or newer is needed"
