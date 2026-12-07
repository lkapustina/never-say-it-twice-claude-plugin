"""UserPromptSubmit hook: runs when the person sends a message, before Claude reads it.

Two jobs, each on its own:
  - an entry whose task words are in the message is brought up now (recall.py);
  - a message that reads like a decision gets one line reminding Claude to record it (nudge.py).
What is added goes next to the message; the message itself is never changed or stopped.
"""
from typing import Optional

from . import hookio, nudge, recall

MOST_CHARS = 20000  # of a very long message, only the start is looked at


def answer(call: dict, env: dict, today=None) -> Optional[str]:
    prompt = call.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    prompt = prompt[:MOST_CHARS]
    root = hookio.project_root(call, env)
    parts = []
    try:
        parts.append(recall.for_prompt(prompt, call, env, root))
    except Exception:
        pass
    try:
        parts.append(nudge.line(prompt, root, env, today))
    except Exception:
        pass
    return "\n\n".join(part for part in parts if part) or None


def run(stdin_text: str, env: dict, out) -> int:
    try:
        text = answer(hookio.given(stdin_text), env)
        if text:
            hookio.answer(out, "UserPromptSubmit", {"additionalContext": text})
    except Exception:  # the message goes to Claude as if this hook were not there
        pass
    return 0
