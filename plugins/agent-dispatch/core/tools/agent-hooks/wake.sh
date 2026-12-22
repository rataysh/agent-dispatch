#!/bin/sh
# Stop hook of the dispatcher chat only (root .claude/settings.json, "asyncRewake": true):
# waits for an event of launched agents and wakes the chat. Body: tools/dispatch/dispatch watch.
# Exits 0 (nothing to wait for) when: UML_ROLE is set (a launched agent, not the dispatcher),
# UML_WAKE=0 (opt out for an ordinary chat in the hub root), or there is no executable dispatch script.
# stdin (hook JSON with session_id) goes to `watch --hook-stdin`: another chat named dispatcher in
# $UML_STATE/dispatcher.json — or none named yet — exit 0 at once: the role is given by the owner's words (dispatcher-claim.py).
[ -n "${UML_ROLE:-}" ] && exit 0
[ "${UML_WAKE:-1}" = 0 ] && exit 0
hub=$(cd "$(dirname "$0")/../.." && pwd) || exit 0
d="$hub/tools/dispatch/dispatch"
[ -x "$d" ] || exit 0
# $1 — the timeout of this very hook in settings.json, seconds: one place for both, so a chat started with
# older settings (no argument, timeout 3600) still gets a watcher that leaves before Claude Code kills it.
case "${1:-}" in ''|*[!0-9]*) t=3600 ;; *) t=$1 ;; esac
exec "$d" watch --timeout $((t - 300)) --hook-stdin
