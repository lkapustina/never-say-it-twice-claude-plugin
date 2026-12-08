"""Brings a scoped entry up at the moment it applies.

The session-start index lists every scoped entry in one line. Here an entry is given again,
in full, the first time the session touches what it is about:

  - a file is read, searched or changed  the entry is added as a note next to the tool's result
  - a command is about to run            the call is held back once, with the entry as the reason
  - the person's message has a task word the entry is added as a note next to the message

A note on a tool call only reaches Claude together with the call's result. For a file that is
soon enough: Claude has the rule before its next step and can still put the file right. For a
command it is too late, because the command has run by then, and a push or an install is not
taken back. So a command is held back once: Claude reads the rule, then runs the command again,
changed or unchanged, and that one goes through.

A hold-back shows in a session's record as a denied call, also when the command already followed
the rule. So it is kept for when it is needed: a command is not held back for an entry that was
in this session's index not long ago (INDEX_MINUTES), or that this session saved itself not
longer ago than that. Claude has that rule in front of it; the entry then comes as a note with
the result, once. It is still held back when the entry was left out of the index for room, was
written after the index by anyone else (another session, the person), when that is longer ago,
in a subagent (which saw neither), and always for an entry that names what breaks it.

Each entry is given once per session (shown.py keeps the ids); after a compaction or /clear
the list starts again. Nothing is given, and nothing is ever held back, when that list cannot
be kept.

Claude can send several commands in one go. They are all checked before Claude has read the
answer to the first, so a matching command that comes within a moment of the entry being given
is held back as well, with a short pointer to the entry instead of its text again.
"""
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import scope, secretscan, usage
from .session_start import line
from .shown import Shown, saved_lately
from .store import Entry, Store

MOST = 5  # entries given in one go; the rest come up at the next matching call
INDEX_MINUTES = 20  # for this long after a session's index, or after the session saved an entry itself, that entry needs no hold-back
FILE_TOOLS = ("Read", "Edit", "Write", "NotebookEdit", "Grep", "Glob")

NOTE = "Project memory (never-say-it-twice): %s to %s. Follow %s there, and leave %s out of other work.\n%s"
HELD = (
    "Held back once by the never-say-it-twice plugin, so that you read this before the command runs. "
    "Nothing is wrong with the call itself.\n"
    "Project memory: %s to this command.\n%s\n"
    "If the command already follows %s, run it again unchanged and it will go through. If not, change it first."
)
TOGETHER = (
    "Held back by the never-say-it-twice plugin together with a command you sent just before it: the project memory "
    "given there (id: %s) applies to this command too. Read it, then run this command again, changed if the rule asks for it."
)


def scoped_entries(root: str) -> List[Entry]:
    return [entry for entry in Store(root).load()[0] if entry.status == "active" and entry.scoped]


def session(call: dict, env: dict) -> Shown:
    return Shown(env, call.get("session_id"), call.get("agent_id"))


def fresh(entries: Sequence[Entry], state: Shown, env: dict, root: str) -> List[Entry]:
    """Those of `entries` this session has not been given yet. They are noted as given from here on."""
    if not entries or not state.usable:
        return []
    seen = state.ids()
    unseen = [entry for entry in entries if entry.id not in seen]
    if not unseen:
        return []
    known = secretscan.project_secrets(root, env)
    new = []  # type: List[Entry]
    for entry in unseen:
        if not secretscan.scan_all(entry.texts(), known):  # one that holds a secret is named to the person by the index instead
            new.append(entry)
            if len(new) == MOST:
                break
    if not new or not state.add([entry.id for entry in new]):
        return []
    usage.record(env, root, [entry.id for entry in new])  # each came up, once in this session
    return new


def in_front(call: dict, env: dict, now: Optional[float] = None) -> Set[str]:
    """The entries Claude has in front of it: from this session's index, or because this session saved
    them itself (`nsit add`, `update`, `supersede`), each while that is not long ago."""
    if call.get("agent_id"):
        return set()  # a subagent starts without the index, and without what the main conversation wrote
    index = Shown(env, call.get("session_id"), kind="index")
    age = index.age(now)
    listed = index.ids() if age is not None and age <= INDEX_MINUTES * 60 else set()
    return listed | saved_lately(env, call.get("session_id"), INDEX_MINUTES * 60, now)


def _words(entries: Sequence[Entry]) -> Dict[str, str]:
    one = len(entries) == 1
    return {"apply": "this entry applies" if one else "these entries apply", "it": "it" if one else "them"}


def note(entries: Sequence[Entry], what: str) -> str:
    words = _words(entries)
    return NOTE % (words["apply"], what, words["it"], words["it"], "\n".join(line(entry) for entry in entries))


def held(entries: Sequence[Entry]) -> str:
    words = _words(entries)
    return HELD % (words["apply"], "\n".join(line(entry) for entry in entries), words["it"])


def _files(tool: str, tool_input: dict, root: str, cwd: str) -> List[str]:
    """The files or folders a file tool is pointed at, as paths from the project's top."""
    named = []  # type: List[str]
    for key in ("file_path", "notebook_path", "path"):
        value = tool_input.get(key)
        if isinstance(value, str) and value:
            named.append(value)
    base = named[0] if named else cwd
    for key in ("pattern",) if tool == "Glob" else ("glob",) if tool == "Grep" else ():
        value = tool_input.get(key)
        prefix = scope.static_prefix(value) if isinstance(value, str) else ""
        if prefix:
            named.append(prefix if prefix.startswith(("/", "~")) else base.rstrip("/") + "/" + prefix)
    found = []  # type: List[str]
    for path in named:
        inside = scope.relative(path, root, cwd)
        if inside and inside not in found:
            found.append(inside)
    return found


def for_tool(tool: str, tool_input: dict, cwd: str, call: dict, env: dict, root: str) -> Optional[Dict[str, str]]:
    """The answer for one tool call: hold it back once, add a note, or None."""
    entries = scoped_entries(root)
    if not entries:
        return None
    stop = []  # type: List[Entry]  # the command waits for these
    tell = []  # type: List[Entry]  # these go next to the call's result
    if tool == "Bash":
        command = tool_input.get("command")
        if not isinstance(command, str):
            return None
        redirected = []  # type: List[Tuple[int, str]]
        commands = scope.commands_in(command, written=redirected)
        stop = [entry for entry in entries if any(scope.command_matches(pattern, commands) for pattern in entry.commands)]
        known = in_front(call, env) if stop else set()
        told = [entry for entry in stop if entry.id in known and not entry.guarded]  # in the index, or saved here: a note will do
        stop = [entry for entry in stop if entry not in told]
        named = scope.path_words(commands + [[">"] + [word for _place, word in redirected]], root, cwd)
        tell = told + [entry for entry in entries if entry not in stop and entry not in told and any(scope.path_matches(entry.paths, path) for path in named)]
        what = "this command" if told else "the files this command names"
    elif tool in FILE_TOOLS:
        named = _files(tool, tool_input, root, cwd)
        tell = [entry for entry in entries if any(scope.path_matches(entry.paths, path) for path in named)]
        what = "`%s`" % named[0] if named else "this file"
    else:
        return None
    if not stop and not tell:
        return None
    state = session(call, env)
    moment_ago = state.just_given()
    given = fresh(stop + tell, state, env, root)
    if any(entry in stop for entry in given):
        return {"permissionDecision": "deny", "permissionDecisionReason": held(given)}
    unread = [entry.id for entry in stop if entry.id in moment_ago]
    if unread:
        return {"permissionDecision": "deny", "permissionDecisionReason": TOGETHER % ", ".join(unread)}
    return {"additionalContext": note(given, what)} if given else None


def for_prompt(prompt: str, call: dict, env: dict, root: str) -> Optional[str]:
    """The entries whose task words are in the person's message, as a note. None when there are none."""
    matching = [entry for entry in scoped_entries(root) if scope.task_matches(entry.tasks, prompt)]
    given = fresh(matching, session(call, env), env, root)
    return note(given, "the kind of work this message is about") if given else None
