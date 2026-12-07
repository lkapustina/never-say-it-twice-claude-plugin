"""Stop hook: before a turn ends, ask once whether a failure of this turn is worth recording.

Claude Code runs the Stop hook when Claude is about to end its turn. When a command failed in
this turn and may hold a lesson (it did not work again, or it worked again without a file
having been edited in between) and nothing was recorded since (post_tool_use.py keeps those
notes), the hook hands Claude one question as `additionalContext`. Claude Code then lets
Claude go on, so that it can record the lesson, or end the turn at once with nothing to record.
The question is firmer when a failure read like a lesson and another command worked after it
(failures.py has both wordings).

It asks once per turn and never loops:
  - when Claude Code says the turn is already going on because of a Stop hook, nothing is asked;
  - before the question is handed over, the turn is noted as asked; if that note cannot be
    written, nothing is asked;
  - the failures of a turn are forgotten when the person's next message starts a new turn.
"""
from typing import Optional

from . import failures, hookio
from .shown import Turn


def answer(call: dict, env: dict) -> Optional[str]:
    """The question for Claude, or None to let the turn end."""
    if call.get("stop_hook_active"):
        return None
    turn = Turn(env, call.get("session_id"), call.get("prompt_id"))
    notes = turn.read()
    if "asked" in notes:
        return None
    text = failures.question(notes)
    if not text or not turn.add(["asked"]):
        return None
    return text


def run(stdin_text: str, env: dict, out) -> int:
    try:
        text = answer(hookio.given(stdin_text), env)
        if text:
            hookio.answer(out, "Stop", {"additionalContext": text})
    except Exception:  # the turn ends as if this hook were not there
        pass
    return 0
