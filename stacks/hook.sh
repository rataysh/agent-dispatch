#!/bin/sh
# Runs a stack hook: hook.sh <path under stacks/> [args]   (stdin is passed through).
# Registered in stacks/<stack>/settings.json. A light or old copy may lack the file: then exit 0, because
# `python3 <missing file>` exits 2, and code 2 of a PreToolUse hook blocks the call.
file="$(dirname "$0")/${1:-}"
[ -f "$file" ] || exit 0
shift
exec python3 -B "$file" "$@"
