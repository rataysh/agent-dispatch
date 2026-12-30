#!/bin/sh
# The only hook of the plugin. An ordinary chat leaves in its first lines: nothing here speaks unless the chat is the dispatcher
# (dispatcher.json) or the person appoints it. Launched agents (UML_ROLE) have hooks of their own.
#   hook.sh prompt [codex] | start [codex] | guards <name>… | watch <seconds> | mine | switch on|off
[ -n "${UML_ROLE:-}" ] && exit 0
# A chat opened in the person's own folder (hub.json, no dispatcher code of its own) works with that folder and the state it names:
# the same rule as personal.settle. Anyone can put a hub.json into a repository, so it counts only if the state is right in
# ~/.local/state and knows this folder as its own, or the person named the folder in AGENT_DISPATCH_HOME. Otherwise it is an ordinary folder.
here=${CLAUDE_PROJECT_DIR:-$PWD}
home=
while [ -n "$here" ]; do
  if [ -f "$here/hub.json" ]; then [ -e "$here/tools/dispatch" ] || home=$here; break; fi
  here=${here%/*}
done
if [ -n "$home" ]; then
  named=$(sed -n 's/.*"state" *: *"\([^"]*\)".*/\1/p' "$home/hub.json" | head -n 1)
  case $named in "~/"*) named=$HOME/${named#"~/"} ;; esac
  named=${named:-$HOME/.local/state/agent-dispatch-plugin}
  case $named in "$HOME/.local/state/"*) short=${named#"$HOME/.local/state/"} ;; *) short= ;; esac
  case $short in ''|.*|*/*) home= ;; esac
  if [ -n "$home" ] && [ "${AGENT_DISPATCH_HOME:-}" != "$home" ]; then
    grep -qF "\"home\": \"$home\"" "$named/core/engine.json" 2>/dev/null || home=
  fi
fi
if [ -n "$home" ]; then
  UML_STATE=${UML_STATE:-$named}
  AGENT_DISPATCH_HOME=${AGENT_DISPATCH_HOME:-$home}
  export AGENT_DISPATCH_HOME UML_STATE
fi
state=${UML_STATE:-$HOME/.local/state/agent-dispatch-plugin}
engine=$state/core
root=$(cd "$(dirname "$0")/.." && pwd) || exit 0
event=${1:-}
[ $# -gt 0 ] && shift

# Is this event of the dispatcher's chat? The field of the event itself: inside a text or a command its quotes would be escaped.
dispatcher() {
  [ -f "$state/dispatcher.json" ] || return 1
  sid=$(sed -n 's/^ *"session_id": *"\([^"]*\)".*/\1/p' "$state/dispatcher.json")
  [ -n "$sid" ] || return 1
  case $input in *'"session_id":"'"$sid"'"'*|*'"session_id": "'"$sid"'"'*) return 0 ;; esac
  return 1
}

case $event in
switch)
  exec python3 -B "$root/core/tools/dispatch/switch.py" "${1:-}" "$state" ;;
prompt)
  input=$(cat)
  # an answer copied from the page takes its card off; the words of an appointment, if it is one too, go first
  answered=
  if [ ! -e "$state/off" ] && [ -f "$engine/.claude/hooks/card-answer.py" ] && dispatcher; then
    answered=$(printf '%s' "$input" | python3 -B "$engine/.claude/hooks/card-answer.py")
  fi
  leave() { [ -z "$answered" ] || printf '%s\n' "$answered"; exit 0; }
  # the message itself, not the path of the folder next to it; could not be cut out — the whole event is looked at
  said=$input
  case $input in *[Dd]ispatch*)
    said=$(printf '%s' "$input" | LC_ALL=C sed -nE 's/.*"prompt" *: *"(([^"\\]|\\.)*)".*/=\1/p' 2>/dev/null)
    said=${said:-$input} ;;
  esac
  [ -n "$home" ] || case $said in *[Dd]ispatch*) ;; *) leave ;; esac  # there the person may say it in their own language
  [ ! -e "$state/off" ] || case $said in *agent-dispatch:*) ;; *) exit 0 ;; esac
  claimed=$(printf '%s' "$input" | python3 -B "$root/core/tools/dispatch/engine.py" claim "${1:-claude}")
  [ -z "$claimed" ] || { printf '%s\n' "$claimed"; exit 0; }
  leave ;;
esac

[ -e "$state/off" ] && exit 0
# this computer helps another one: any chat here keeps its connection and its version of the tool alive
if [ "$event" = start ] && [ -f "$state/helper.json" ]; then
  python3 -B "$root/core/tools/dispatch/engine.py" refresh "${1:-claude}"
  exit 0
fi
[ -f "$state/dispatcher.json" ] || exit 0
input=$(cat)
dispatcher || exit 0

case $event in
mine)  # asked by idle.ts
  echo mine; exit 0 ;;
start)
  printf '%s' "$input" | python3 -B "$root/core/tools/dispatch/engine.py" refresh
  said=$(printf '%s' "$input" | python3 -B "$engine/.claude/hooks/recall.py")
  [ -z "$said" ] || printf '%s\nThe command: %s\nHow to work: %s — read it again, it is not in your memory any more.\n' "$said" "$engine/tools/dispatch/dispatch" "$root/skills/dispatch/SKILL.md"
  exit 0 ;;
guards)
  [ -f "$engine/tools/agent-hooks/hub-hook.sh" ] || { echo "agent-dispatch: its working copy $engine is gone, so the dispatcher's guards cannot run. Appoint the dispatcher again: /agent-dispatch:dispatch" >&2; exit 2; }
  for name in "$@"; do
    said=$(printf '%s' "$input" | UML_ALL_HOOKS=1 sh "$engine/tools/agent-hooks/hub-hook.sh" "$name.py")
    code=$?
    [ -z "$said" ] || printf '%s\n' "$said"
    [ $code -eq 0 ] && [ -z "$said" ] || exit $code
  done
  exit 0 ;;
watch)
  printf '%s' "$input" | "$engine/tools/agent-hooks/wake.sh" "$1"
  exit $? ;;
esac
exit 0
