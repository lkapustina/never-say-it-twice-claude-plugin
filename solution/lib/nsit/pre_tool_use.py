"""PreToolUse hook: runs before Claude's Bash, file and search calls.

Two jobs, each on its own, so that a fault in one never stops the other or the session:
  - the plugin's own `nsit` command is let through without a permission prompt (approve.py);
  - an entry that applies to this file or this command is brought up now (recall.py).
"""
import os
from typing import Dict, Optional

from . import approve, hookio, recall


def answer(call: dict, env: dict) -> Optional[Dict[str, str]]:
    tool, tool_input = call.get("tool_name"), call.get("tool_input")
    if not isinstance(tool, str) or not isinstance(tool_input, dict):
        return None
    cwd = hookio.working_folder(call)
    reply = {}  # type: Dict[str, str]
    if tool == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return None
        try:
            approved = approve.decide(command, cwd, env)
        except Exception:
            approved = None
        if approved and "permissionDecision" in approved:
            return approved  # the plugin's own command: never held back
        reply.update(approved or {})
    try:
        recalled = recall.for_tool(tool, tool_input, cwd, call, env, hookio.project_root(call, env))
    except Exception:
        recalled = None
    if recalled:
        if "additionalContext" in reply and "additionalContext" in recalled:
            recalled["additionalContext"] = reply["additionalContext"] + "\n\n" + recalled["additionalContext"]
        reply.update(recalled)
    return reply or None


def run(stdin_text: str, env: dict, out) -> int:
    """Prints the hook's answer as the JSON object Claude Code expects, or nothing."""
    try:
        reply = answer(hookio.given(stdin_text), env)
        if reply:
            hookio.answer(out, "PreToolUse", reply)
    except Exception:  # whatever went wrong here, the call goes on as if this hook were not there
        pass
    return 0
