#!/usr/bin/env python3
"""Antigravity hook (.agents/hooks.json) — runs the hub guards of Claude Code for an agent started by `dispatch start`.

Why: the guards read Claude's JSON; Antigravity has the same events under other names. This file only translates:
which guards run is read from the run's settings file ($UML_SETTINGS: agent-settings.json plus the stack), so there is
one list of guards. PreToolUse: run_command → Bash, file tools → Write or Edit. PreInvocation number 0 → UserPromptSubmit
(start of the turn for status-gate), Stop → Stop. Without UML_ROLE (the owner's own chat) and on any error it answers {}.

    printf '{"hookEventName":"PreToolUse","toolCall":{"name":"run_command","args":{"CommandLine":"git push -f"}}}' | \\
        UML_ROLE=lead UML_HUB=$PWD UML_SETTINGS=tools/dispatch/agent-settings.json python3 tools/agent-hooks/antigravity.py
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def first(args: dict, *names):
    return next((args[n] for n in names if isinstance(args.get(n), str)), "")


def tool_call(call: dict) -> tuple[str, dict] | None:
    """Antigravity tool call → (Claude tool name, its input)."""
    name, args = call.get("name"), call.get("args") or {}
    path = first(args, "Path", "TargetFile", "AbsolutePath", "FilePath")
    if name == "run_command":
        return "Bash", {"command": first(args, "CommandLine", "Command")}
    if name in ("write_file", "write_to_file", "create_file"):
        return "Write", {"file_path": path, "content": first(args, "Content", "CodeContent")}
    if name == "edit_file" and isinstance(args.get("Edits"), list):
        return "MultiEdit", {"file_path": path, "edits": [{"new_string": first(e, "Replacement", "ReplacementContent")} for e in args["Edits"] if isinstance(e, dict)]}
    if name in ("edit_file", "replace_file_content"):
        return "Edit", {"file_path": path, "new_string": first(args, "Replacement", "ReplacementContent")}
    if name == "multi_replace_file_content":
        chunks = [c for c in args.get("ReplacementChunks") or [] if isinstance(c, dict)]
        return "MultiEdit", {"file_path": path, "edits": [{"new_string": first(c, "ReplacementContent", "Replacement")} for c in chunks]}
    return None


def translate(data: dict) -> dict | None:
    """Payload of Claude Code for this event, or None when the guards have nothing to look at."""
    out = {"session_id": str(data.get("conversationId") or ""), "cwd": data.get("cwd") or os.getcwd()}
    event = data.get("hookEventName")
    if event == "PreToolUse":
        call = tool_call(data.get("toolCall") or {})
        return {**out, "hook_event_name": event, "tool_name": call[0], "tool_input": call[1]} if call else None
    if event == "PreInvocation":
        return None if data.get("invocationNum") else {**out, "hook_event_name": "UserPromptSubmit"}
    if event == "Stop":
        return {**out, "hook_event_name": event, "stop_hook_active": bool(data.get("continuationActive"))}
    return None


def guards(payload: dict, settings: dict) -> list[dict]:
    groups = (settings.get("hooks") or {}).get(payload["hook_event_name"]) or []
    tool = payload.get("tool_name")
    return [h for g in groups if not (tool and g.get("matcher")) or re.fullmatch(g["matcher"], tool) for h in g["hooks"]]


def run(payload: dict, settings: dict, env: dict) -> str | None:
    """Reason of the first guard that refuses, or None."""
    for hook in guards(payload, settings):
        try:
            p = subprocess.run(["/bin/sh", "-c", hook["command"]], input=json.dumps(payload, ensure_ascii=False), text=True,
                               capture_output=True, cwd=env["UML_HUB"], env=env, timeout=hook.get("timeout") or 30)
            out = json.loads(p.stdout) if p.stdout.strip() else {}
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            if payload["hook_event_name"] == "PreToolUse":
                return f"the guard failed, so the call is denied: {type(e).__name__}: {e}"
            print(f"[antigravity] hook skipped: {e}", file=sys.stderr)
            continue
        if p.returncode == 2 and payload["hook_event_name"] == "PreToolUse":
            return p.stderr.strip() or "the guard did not start"
        told = out.get("hookSpecificOutput") or {}
        if told.get("permissionDecision") == "deny":
            return told.get("permissionDecisionReason") or "denied by the rules of the hub"
        if out.get("decision") == "block":
            return out.get("reason") or "the turn is not finished"
    return None


def answer(data: dict, env: dict) -> dict:
    if not env.get("UML_ROLE") or not env.get("UML_HUB") or not env.get("UML_SETTINGS"):
        return {}
    payload = translate(data)
    if payload is None:
        return {}
    project = env.get("UML_PROJECT") or "hub"
    root = Path(env["UML_HUB"])
    env = {**env, "UML_ALL_HOOKS": "1", "CLAUDE_PROJECT_DIR": str(root if project == "hub" or env.get("UML_REPO") else root / "projects" / project)}
    why = run(payload, json.loads(Path(env["UML_SETTINGS"]).read_text(encoding="utf-8")), env)
    if not why or payload["hook_event_name"] == "UserPromptSubmit":
        return {}
    return {"decision": "continue" if payload["hook_event_name"] == "Stop" else "deny", "reason": why}


def main() -> int:
    try:
        out = answer(json.load(sys.stdin), dict(os.environ))
    except Exception as e:  # noqa: BLE001  a hook never breaks the session
        print(f"[antigravity] check skipped: {type(e).__name__}: {e}", file=sys.stderr)
        out = {}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
