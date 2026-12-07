"""UserPromptSubmit hook: runs when the person sends a message, before Claude reads it.

Four jobs, each on its own:
  - an entry whose day has passed or whose condition is met is ended, and Claude is told (until.py);
  - an entry whose task words are in the message is brought up now (recall.py);
  - when the message reads as if an entry's condition in words has happened, Claude is asked to
    check and end that entry (until.py);
  - a message that reads like a decision gets one line reminding Claude to record it (nudge.py).
What is added goes next to the message; the message itself is never changed or stopped.
"""
import datetime
from typing import List, Optional

from . import hookio, nudge, recall, secretscan, until
from .session_start import line
from .shown import Shown
from .store import Entry, Store

MOST_CHARS = 20000  # of a very long message, only the start is looked at
MOST_ASKED = 3

ENDED = (
    "Project memory (never-say-it-twice): the plugin ended what is listed here just now, because its \"Until\" was reached. "
    "It no longer applies: do not follow it from here on. Tell the person in one line.\n%s"
)
HAPPENED = (
    "Project memory (never-say-it-twice): this message reads as if the end of %s has come. Check that it has really "
    "happened, and ask the person if you cannot tell. If it has, end the entry with `nsit retire <id> --why '...'` and tell "
    "the person in one line. If it has not, leave the entry as it is.\n%s"
)


def _ended(root: str, env: dict, today: str) -> Optional[str]:
    store = Store(root)
    entries = [entry for entry in store.load()[0] if entry.status == "active" and until.ends_by_itself(entry)]
    done = [item for item in until.end_reached(store, entries, env, today) if not item.problem]
    if not done:
        return None
    return ENDED % "\n".join('- "%s" Ended because %s. (id: %s)' % (item.entry.rule, item.reason, item.entry.id) for item in done)


def _happened(prompt: str, call: dict, env: dict, root: str) -> Optional[str]:
    """Entries whose condition in words the message seems to say has happened. Each is asked about once per session."""
    found = until.said(prompt, Store(root).load()[0])
    state = Shown(env, call.get("session_id"), "until")
    if not found or not state.usable:
        return None
    seen = state.ids()
    known = secretscan.project_secrets(root, env)
    new = []  # type: List[Entry]
    for entry in found:
        if entry.id not in seen and not secretscan.scan_all(entry.texts(), known):
            new.append(entry)
    new = new[:MOST_ASKED]
    if not new or not state.add([entry.id for entry in new]):
        return None
    return HAPPENED % ("an entry" if len(new) == 1 else "these entries", "\n".join(line(entry) for entry in new))


def answer(call: dict, env: dict, today: Optional[datetime.date] = None) -> Optional[str]:
    prompt = call.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return None
    prompt = prompt[:MOST_CHARS]
    root = hookio.project_root(call, env)
    day = today or datetime.date.today()
    jobs = (
        lambda: _ended(root, env, day.isoformat()),
        lambda: recall.for_prompt(prompt, call, env, root),
        lambda: _happened(prompt, call, env, root),
        lambda: nudge.line(prompt, root, env, day),
    )
    parts = []  # type: List[Optional[str]]
    for job in jobs:
        try:
            parts.append(job())
        except Exception:  # one job's fault never costs the others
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
