"""UserPromptSubmit hook: runs when the person sends a message, before Claude reads it.

Five jobs, each on its own:
  - the notes of the last turn are dropped and a new turn begins. When the message asks to lift a
    block, to allow a blocked action or to change a blocked entry, that is noted for this turn:
    only then does guard.py let the `nsit` command for it through;
  - an entry whose day has passed or whose condition is met is ended, and Claude is told (until.py);
  - an entry whose task words are in the message is brought up now (recall.py);
  - when the message reads as if an entry's condition in words has happened, Claude is asked to
    check and end that entry (until.py);
  - a message that reads like a decision gets one line reminding Claude to record it (nudge.py).
What is added goes next to the message; the message itself is never changed or stopped.
"""
import datetime
import re
from typing import List, Optional

from . import hookio, instructions, nudge, recall, secretscan, until
from .session_start import line
from .shown import Shown, Turn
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


STILL_SAID = (
    "Lines of the project's instruction files on the subject of what ended:\n%s\n"
    "One that still says what the ended entry said is outdated: remove or replace it with the Edit tool, and tell the "
    "person in one line. One about something else: leave it."
)
MOST_LINES = 5
GRANT = (
    "Project memory (never-say-it-twice): this message may ask to lift a block, to allow a blocked action, or to change "
    "or end a rule that is in the way. %s (its block is on, or it held a call back in this session):\n%s\n"
    "Only if the person's message asks for it, and only for the entry they mean: `nsit allow <id> --why '...'` lets a "
    "blocked entry's action through for the rest of this turn (the block stays on); `nsit unblock <id> --why '...'` lifts "
    "the block; `nsit update`, `supersede` and `retire` change or end the entry. These commands go through in this turn "
    "only. Do no more than the message asks: \"lift the block\" is `nsit unblock`, not the end of the rule. If the "
    "message is about something else, leave the entries as they are."
)
# The message speaks of lifting, allowing or changing a rule. That alone opens nothing: _new_turn() also wants the
# message to name the entry, to speak of a block, or to answer what was stopped in the turn before.
_LIFT = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        unblock(?:ed|ing)?
      | (?:lift|remove|drop|clear|undo|turn\s+off|switch\s+off|disable|end|stop|cancel|suspend|pause|get\s+rid\s+of)\s+(?:the\s+|that\s+|this\s+|your\s+|its\s+|a\s+)?
        (?:[a-z-]+\s+)?(?:block|ban|blocking|restriction|rule|guard|entry)
      | (?:block|ban|restriction|rule|entry)\s+(?:can\s+go|(?:is|are)\s+(?:lifted|off|over|gone|obsolete|outdated|wrong|no\s+longer)
          |no\s+longer\s+(?:applies|holds)|does(?:n['’]?t|\s+not)\s+(?:apply|hold))
      | (?:i|we)\s+(?:allow|permit|approve|authori[sz]e|grant) | (?:allow|permit)(?:ed|s)? | permission\s+(?:granted|to)
      | you\s+(?:may|can|are\s+allowed\s+to|have\s+(?:my\s+)?permission) | (?:it(?:['’]s|\s+is)|that(?:['’]s|\s+is))\s+(?:fine|ok|okay|allowed)\s+(?:to|this|now|for)
      | (?:make|as|grant|is)\s+an?\s+exception | exception\s+(?:for|to|from)\s+(?:the|this|that)\s+(?:rule|block|ban) | override\s+(?:the|this|that|it)
      | (?:just\s+)?this\s+(?:once|one\s+time|time\s+only) | for\s+once
      | (?:do|run|push|edit|change|install|commit|merge|deploy|delete|go\s+ahead)(?![A-Za-z])[^.!?\n]{0,40}?(?<![A-Za-z])(?:anyway|all\s+the\s+same|regardless)
      | (?:retire|end|drop|delete|remove|forget|scrap|change|update|replace|rewrite|supersede|reword)\s+(?:the\s+|that\s+|this\s+)?(?:[a-z-]+\s+)?(?:rule|entry)
    )(?![A-Za-z])"""
)
# A short yes: it answers what Claude asked after a block stopped it in the turn before.
_YES = re.compile(
    r"(?i)^\W*(?:yes|yep|yeah|yup|y|ok|okay|sure|fine|go\s+ahead|go\s+for\s+it|do\s+it|do\s+that|please\s+do|proceed|allowed|approved|granted|confirmed|agreed|i\s+agree|i\s+confirm)(?![A-Za-z])"
)
# A short answer that gives leave, without a yes in front: "I allow it, the generator is down."
_LEAVE = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        (?:i|we)\s+(?:allow|permit|approve|authori[sz]e|grant) | (?:allow|permit)(?:ed)?\s+(?:it|this|that) | permission\s+granted
      | (?:do|run|push|edit|change|install|commit|merge|deploy|delete)\s+(?:it|that|this)\s+(?:anyway|all\s+the\s+same|regardless)
      | make\s+an\s+exception | lift\s+it | unblock\s+it
    )(?![A-Za-z])"""
)
# A plain permission: the person lets Claude do what a rule forbids, without saying which rule. "You can find
# the config in ..." is none: "you can" tells where or how as often as it allows.
_PERMIT = re.compile(
    r"""(?ix)(?<![A-Za-z])(?:
        (?:i|we)\s+(?:do\s+)?(?:allow|permit|approve|authori[sz]e|grant) | (?:allow|permit)(?:ed)?\s+(?:it|this|that)
      | permission\s+granted | you\s+have\s+(?:my\s+|our\s+)?permission | you\s+are\s+allowed\s+to
      | you\s+may(?!\s+(?:need|want|find|have|notice|see|wish|also|be|not|well|as\s+well)(?![A-Za-z]))
      | (?:just\s+)?this\s+(?:once|one\s+time|time\s+only) | for\s+once
      | go\s+ahead(?=\s+and(?![A-Za-z])|\s+with(?![A-Za-z])|\s*[,.!]|\s*$)
      | make\s+an\s+exception
      | (?:do|run|push|edit|change|install|commit|merge|deploy|delete)\s+(?:it|that|this)\s+(?:anyway|all\s+the\s+same|regardless)
    )(?![A-Za-z])"""
)
_NO = re.compile(r"(?i)(?<![A-Za-z])(?:no|not|don['’]?t|never|stop|wait|cancel)(?![A-Za-z])|n['’]t(?![A-Za-z])")
MOST_YES_CHARS = 200


def asks_to_lift(prompt: str) -> bool:
    return _LIFT.search(prompt) is not None


def says_yes(prompt: str) -> bool:
    return len(prompt) <= MOST_YES_CHARS and _YES.match(prompt) is not None and not _NO.search(prompt)


def gives_leave(prompt: str) -> bool:
    """A yes, or a short answer that allows: what the person says after Claude asked about a call that was stopped."""
    return says_yes(prompt) or (len(prompt) <= MOST_YES_CHARS and _LEAVE.search(prompt) is not None and not _NO.search(prompt))


def permits(prompt: str) -> bool:
    """Whether one sentence of the message gives a plain permission ("I allow it", "you may", "this once", "go ahead and ...") and does not say no."""
    from . import guard

    return any(_PERMIT.search(sentence) and not guard._NOT.search(sentence) for sentence in guard._SENTENCE_END.split(prompt))


def _new_turn(prompt: str, call: dict, env: dict, root: str) -> Optional[str]:
    """Begin the notes of this turn, and note what the person's message allows in it.

    - `wish:<id>`: the message asks for the very action that breaks an entry which is not blocked.
      Doing it in this turn is then no breach (guard.py reminds once and counts nothing).
    - `grant:<id>`: the message asks to lift or allow, and means this entry. It names the entry in
      some way, or speaks of a block; or it answers what was stopped in the turn before; or it
      gives a plain permission and the entry has already come up in this session (it was given,
      held back or denied, or an earlier message of the person named it): then the person means
      the rule the session has been working with.
    """
    from . import guard  # here, not at the top: guard builds on session_start, as this module does

    turn = Turn(env, call.get("session_id"), call.get("prompt_id"))
    before = turn.before()
    if not turn.start():
        return None
    guarded = [entry for entry in Store(root).load()[0] if entry.status == "active" and entry.guarded]
    if not guarded:
        return None
    wishes = [entry.id for entry in guarded if entry.block == "" and guard.asks_for_action(entry, prompt)]
    if wishes:
        turn.add(["wish:" + entry_id for entry_id in wishes])
    reminded = Shown(env, call.get("session_id"), kind="held").ids()  # the entries that held a call back in this session
    in_the_way = [entry for entry in guarded if entry.blocked or entry.id in reminded]
    spoken = Shown(env, call.get("session_id"), kind="spoken")  # the entries the person's messages of this session have named
    named = [entry for entry in guarded if guard.speaks_of(entry, prompt)]
    come_up = reminded | Shown(env, call.get("session_id")).ids() | spoken.ids()
    if named:
        spoken.add([entry.id for entry in named])
    if not in_the_way:
        return None
    stopped = set(note[len("denied:"):] for note in before if note.startswith("denied:"))
    meant = []  # type: List[Entry]
    if asks_to_lift(prompt):
        meant = [entry for entry in in_the_way if entry in named]
        if not meant and guard.speaks_of_a_block(prompt):
            meant = list(in_the_way)
    if gives_leave(prompt):
        meant += [entry for entry in in_the_way if entry.id in stopped and entry not in meant]
    if permits(prompt):  # no name needed for a rule this session has already had in front of it
        meant += [entry for entry in in_the_way if (entry.id in come_up or entry.id in stopped) and entry not in meant]
    if not meant or not turn.add(["grant:" + entry.id for entry in meant]):
        return None
    known = secretscan.project_secrets(root, env)
    lines = [line(entry) if not secretscan.scan_all(entry.texts(), known) else "- (id: %s)" % entry.id for entry in meant]
    return GRANT % ("This entry is in the way" if len(meant) == 1 else "These entries are in the way", "\n".join(lines))


def _ended(root: str, env: dict, today: str) -> Optional[str]:
    store = Store(root)
    entries = [entry for entry in store.load()[0] if entry.status == "active" and until.ends_by_itself(entry)]
    done = [item for item in until.end_reached(store, entries, env, today) if not item.problem]
    if not done:
        return None
    text = ENDED % "\n".join('- "%s" Ended because %s. (id: %s)' % (item.entry.rule, item.reason, item.entry.id) for item in done)
    try:  # a line of CLAUDE.md that still says what just ended is outdated now
        files = instructions.Files(root)
        lines = []  # type: List[str]
        for item in done:
            for found in instructions.for_entry(files, item.entry):
                shown = "  %s: %s" % (found.line.place, found.line.quoted(160))
                if shown not in lines:
                    lines.append(shown)
        if lines:
            text += "\n" + STILL_SAID % "\n".join(lines[:MOST_LINES])
    except Exception:
        pass
    return text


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
        lambda: _new_turn(prompt, call, env, root),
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
