"""What every hook shares: reading the JSON Claude Code hands over, finding the project, answering."""
import json
import os
from typing import Dict

from .store import find_root


def given(stdin_text: str) -> dict:
    """The hook's input. An empty dict when it is missing or not what Claude Code sends."""
    try:
        call = json.loads(stdin_text) if stdin_text.strip() else {}
    except ValueError:
        return {}
    return call if isinstance(call, dict) else {}


def working_folder(call: dict) -> str:
    cwd = call.get("cwd")
    return cwd if isinstance(cwd, str) and os.path.isdir(cwd) else os.getcwd()


def project_root(call: dict, env: dict) -> str:
    """The folder whose memory this session uses: where Claude was started, or the store above it."""
    start = env.get("CLAUDE_PROJECT_DIR")
    if not isinstance(start, str) or not os.path.isdir(start):
        start = working_folder(call)
    return find_root(start)


def answer(out, event: str, fields: Dict[str, str]) -> None:
    """Print the one JSON object Claude Code expects from a hook, and nothing else."""
    reply = dict(fields)
    reply["hookEventName"] = event
    out.write(json.dumps({"hookSpecificOutput": reply}) + "\n")
