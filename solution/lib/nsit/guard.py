"""Stops the action that breaks a rule, instead of reminding again.

An entry can name the actions that break it: commands (`breaks_commands`) and files that must
not be changed (`breaks_paths`). Before Claude's Bash, Edit, Write and NotebookEdit calls the
PreToolUse hook looks whether the call is such an action:

  the first time in a session   the call is held back once, with the rule: a reminder.
  done anyway after that        this one call still runs. Once it has run (the PostToolUse hook
                                says so), the rule has been broken: that is noted on the entry
                                (how often, which day) and its block is turned on. A call that
                                never runs, because the person or Claude Code refuses it, is not
                                counted.
  the block is on               the call is denied, every time, in every session, with the rule,
                                the reason and what to do instead. Reading stays allowed.

A block the person lifted (`block: off`) is a reminder again, once per session; nothing is
counted and it never turns itself on. The same holds for one turn when the person's own message
asks for the action ("run npm run seed anyway"): reminded once, nothing counted.

Claude cannot get a rule out of its way by itself. An entry is "in its way" when its block is on,
or when it has held one of Claude's calls back in this session:

  - an `nsit` command that lifts the block (`unblock`), lets the action through (`allow`), or
    changes or ends such an entry (`update`, `supersede`, `retire`) is denied, unless the
    person's message of this turn asked for it: it names the entry or speaks of a block, it
    answers what was stopped in the turn before, or it gives a plain permission ("I allow it
    this once") for a rule that has already come up in this session. The UserPromptSubmit
    hook notes that (user_prompt.py); the note ends with the turn. Turning a block on is
    never denied;
  - the files of such entries, and the session files that hold that note, cannot be changed
    with Edit or Write, or by a command that plainly writes there.

What this cannot see: a command run inside a script or by another program, a file changed by a
program whose command line does not name it, and a wording of the command the patterns do not
cover. The block makes the wrong action hard to do by habit; it is not a sandbox.
"""
import datetime
import os
import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from . import approve, dedupe, scope, secretscan, shown, usage
from .session_start import line
from .shown import Shown, Turn
from .store import Entry, Store

CHANGE_TOOLS = ("Edit", "Write", "NotebookEdit")
LIFTS = ("retire", "supersede", "update", "unblock", "allow")
BROKEN_WHY = "Done again after the reminder in the same session."

HELD = (
    "Held back once by the never-say-it-twice plugin, so that you read this first: %s breaks a rule of this project.\n"
    "%s\n"
    "Do what the rule says instead. If you do it anyway, the plugin notes on the entry that the rule was broken, and "
    "blocks this action from then on, in every session."
)
HELD_LIFTED = (
    "Held back once by the never-say-it-twice plugin, as a reminder: %s goes against a rule of this project.\n"
    "%s\n"
    "The person lifted this rule's block, so nothing is counted and nothing is blocked. If the person asked for this, "
    "send the call again and it goes through. If not, do what the rule says instead."
)
HELD_ASKED = (
    "Held back once by the never-say-it-twice plugin, as a reminder: %s goes against a rule of this project.\n"
    "%s\n"
    "The person's message of this turn asks for this action, so nothing is counted and nothing is blocked. If their "
    "message shows that they want it all the same, send the call again and it goes through, and say in your answer "
    "that it went against this rule. If it does not, do what the rule says instead."
)
TOGETHER = (
    "Held back by the never-say-it-twice plugin together with a call you sent just before it: this one breaks the same "
    "rule (id: %s). Read what was given there first."
)
BLOCKED = (
    "Blocked by the never-say-it-twice plugin: %s breaks a rule of this project, and the rule's block is on%s.\n"
    "Rule: %s\n"
    "Why: %s\n"
    "Instead: %s\n"
    "(%s, %s; id: %s)\n"
    "This is not a reminder: the action is denied every time, in every session. Do not look for another way to do the "
    "same thing. If it has to be done all the same, tell the person and ask: only they can allow it. When their message "
    "says so, `nsit allow %s --why '...'` lets it through for the rest of that turn, and `nsit unblock %s --why '...'` "
    "lifts the block."
)
NO_TEXT = (
    "Blocked by the never-say-it-twice plugin: %s breaks the rule of entry `%s`, whose block is on. The entry's text is "
    "not shown because it looks like it holds a secret: tell the person."
)
NO_INSTEAD = "follow the rule; if that is not possible here, stop and ask the person"
BROKEN = (
    "Project memory (never-say-it-twice): you did this after the reminder, so the plugin has noted on entry `%s` that "
    "its rule was broken (%s) and has turned its block on. From now on %s is denied, in every session. Tell the person "
    "in one line."
)
PASSED = (
    "Project memory (never-say-it-twice): entry `%s` has a block. This call goes through because the person allowed it "
    "for this turn. The block stays on for later turns."
)
NOT_YOURS = (
    "Blocked by the never-say-it-twice plugin: entry `%s` is not yours to change right now: its block is on, or it held "
    "one of your calls back in this session. Only the person can lift a block, allow the action, or change or end "
    "the entry, and their message of this turn does not ask for that. Tell the person what is in the way and why, "
    "and ask. When their message says so, this command goes through in that turn."
)
OWN_FILES = (
    "Blocked by the never-say-it-twice plugin: this would change the plugin's own files (the project memory in "
    "`.never-say-it-twice/`, or its session notes) while entry `%s` has a block or has held a call back in this "
    "session. Entries are changed with `nsit` only, and such an entry only when the person asks for it."
)


# Words that say nothing about which rule a message means.
_PLAIN = frozenset(
    """
    file code chang edit run test mak hand project folder add new rule main master push pull build install commit merg
    branch config src lib app dir path nam lin work need want get set put keep let see find look fix updat delet remov
    creat writ read check start stop open clos mov call show tell ask giv tak way thing tim day part cas kind lik good
    right wrong now today plea thank block allow all any
    """.split()
)
_NOT = re.compile(r"(?i)(?<![A-Za-z])(?:not|never|no|stop|without|nor)(?![A-Za-z])|n['’]t(?![A-Za-z])")
_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n+")  # a dot inside `generated/api.ts` ends nothing
_BLOCK_WORD = re.compile(r"(?i)(?<![A-Za-z])(?:un)?block(?:s|ed|ing)?(?![A-Za-z])")


def _command_words(pattern: str) -> List[str]:
    """`git push * main` as git, push, main: the words of a breaking command without what stands for any words."""
    return [word for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.:-]*", pattern.replace("*", " ")) if word]


def _path_words(text: str) -> List[str]:
    """What is written like a file or folder in a message: `generated/`, `src/api/users.ts`, `schema.sql`."""
    found = []  # type: List[str]
    for word in re.split(r"[\s`'\"()\[\]<>{}|,;=*!?]+", text):
        word = word.rstrip(".:")
        while word.startswith("./"):
            word = word[2:]
        if word and len(word) <= 300 and not word.startswith(("/", "~", "-", "http")) and ("/" in word or re.search(r"\.[A-Za-z0-9]{1,8}$", word)):
            found.append(word.strip("/"))
    return [word for word in found if word]


def _names_action_in(entry: Entry, text: str) -> bool:
    for pattern in entry.breaks_commands:
        words = _command_words(pattern)
        if not words:
            continue
        phrase = r"(?i)(?<![\w-])" + r"\s+".join(re.escape(word) for word in words) + r"(?![\w-])"
        if re.search(phrase, text):  # the command as it is typed
            return True
        telling = [word for word in words[1:] if len(word) >= 3]  # "push to main" for `git push * main`
        if len(telling) >= 2 and all(scope.task_matches([word], text) for word in telling):
            return True
    return any(scope.path_matches(entry.breaks_paths, word) for word in _path_words(text))


def asks_for_action(entry: Entry, message: str) -> bool:
    """Whether one sentence of the message names the action that breaks the entry, and does not say no to it."""
    for sentence in _SENTENCE_END.split(message):
        if sentence.strip() and not _NOT.search(sentence) and _names_action_in(entry, sentence):
            return True
    return False


def speaks_of(entry: Entry, message: str) -> bool:
    """Whether the message names this entry in some way: its id, its action, or words of its rule or of what breaks it."""
    if re.search(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(entry.id), message.lower()) or _names_action_in(entry, message):
        return True
    said = dedupe.tokens(message)
    strong = set()  # words of what breaks it: one is enough
    for pattern in entry.breaks_commands + entry.breaks_paths:
        strong |= set(word for word in dedupe.tokens(pattern.replace("*", " ")) if len(word) >= 3 and word not in _PLAIN)
    if strong & said:
        return True
    telling = set(word for word in dedupe.tokens(entry.rule) if len(word) >= 3 and word not in _PLAIN)
    return len(telling & said) >= 2


def speaks_of_a_block(message: str) -> bool:
    return _BLOCK_WORD.search(message) is not None


def _deny(reason: str) -> Dict[str, str]:
    return {"permissionDecision": "deny", "permissionDecisionReason": reason}


def _times(entry: Entry) -> str:
    count = entry.times_broken
    return "%d time%s%s" % (count, "" if count == 1 else "s", ", last on " + entry.broken_last if entry.broken_last else "")


def blocked_text(entry: Entry, what: str, known: Sequence[secretscan.Known]) -> str:
    """What Claude is told when a blocked action is denied: the rule, the reason, what to do instead."""
    if secretscan.scan_all(entry.texts(), known):
        return NO_TEXT % (what, entry.id)
    since = " since %s" % entry.block_since if entry.block_since else ""
    if entry.times_broken:
        since += " (broken %s)" % _times(entry)
    return BLOCKED % (what, since, entry.rule, entry.why, entry.instead or NO_INSTEAD, entry.who, entry.when, entry.id, entry.id, entry.id)


def _full(path: str, cwd: str) -> str:
    path = os.path.expanduser(path) if path.startswith("~") else path
    return os.path.realpath(path if os.path.isabs(path) else os.path.join(cwd, path))


def _reaches(path: str, below_too: bool, target: str) -> bool:
    """Whether changing `path` changes `target`: it is the target, lies in it, or is removed from above it."""
    path, target = path.rstrip(os.sep) or os.sep, target.rstrip(os.sep) or os.sep
    return path == target or path.startswith(target + os.sep) or (below_too and target.startswith(path.rstrip(os.sep) + os.sep))


def _changed(tool: str, tool_input: dict, cwd: str) -> List[Tuple[str, bool]]:
    """The files or folders this call plainly changes, as (full path, whether all below it goes too).

    Empty for a call that only reads.
    """
    if tool in CHANGE_TOOLS:
        named = [tool_input.get(key) for key in ("file_path", "notebook_path")]
        return [(_full(path, cwd), False) for path in named if isinstance(path, str) and path]
    if tool != "Bash" or not isinstance(tool_input.get("command"), str):
        return []
    redirected = []  # type: List[Tuple[int, str]]
    commands = scope.commands_in(tool_input["command"], written=redirected)
    found = []  # type: List[Tuple[str, bool]]
    for path, below_too in scope.changed_by(commands, redirected, cwd):
        if len(path) > 1000:
            continue
        if scope.has_wildcard(path):  # rm generated/*.ts: what the folder holds
            path, below_too = scope.static_prefix(path) or os.sep, True
        found.append((_full(path, cwd), below_too))
    return found


def _relative(path: str, below_too: bool, root: str) -> Optional[str]:
    """A full path as seen from the project's top. '.' for the top or a folder above it, when all below goes too."""
    top = os.path.realpath(root)
    if path == top or top.startswith(path.rstrip(os.sep) + os.sep):
        return "." if below_too else None
    return scope.relative(path, root)


def _own_files(changed: Sequence[Tuple[str, bool]], root: str, env: dict, blocked: Sequence[Entry]) -> Optional[str]:
    """The id of a blocked entry whose file, or whose session notes, this call would change. None when it would not."""
    store = Store(root)
    notes = shown.folder(env)
    for path, below_too in changed:
        for entry in blocked:
            if _reaches(path, below_too, os.path.realpath(store.path(entry.id))):
                return entry.id
        if notes and _reaches(path, below_too, os.path.realpath(notes)):
            return blocked[0].id
    return None


def _only_turns_the_block_on(words: Sequence[str]) -> bool:
    """`nsit update <id> --block` (or `--broken`, with or without `--block-why`) and nothing more: that makes a rule stricter, which nobody has to allow."""
    options = [word.split("=", 1)[0] for word in words[1:] if word.startswith("-")]
    return bool(options) and all(option in ("--block", "--broken", "--block-why") for option in options) and ("--block" in options or "--broken" in options)


def _lifts(command: str, cwd: str, root: str, granted: Set[str], in_the_way: Sequence[Entry]) -> List[List[str]]:
    """For each nsit command in the line that lifts, allows, changes or ends one of these entries: [action, ids..., 'no' if not granted]."""
    found = []  # type: List[List[str]]
    for words in approve.nsit_commands(command):
        action, _entry, other = approve.action_of(words)
        if action not in LIFTS or _only_turns_the_block_on(words):
            continue
        ids = set(entry.id for entry in in_the_way)
        if other is not None and os.path.realpath(os.path.join(cwd, other)) != os.path.realpath(root):
            try:  # --root names another project: its own blocks decide
                ids = set(entry.id for entry in Store(os.path.join(cwd, other)).load()[0] if entry.status == "active" and entry.blocked)
            except Exception:
                ids = set()
        named = [word for word in words[1:] if word in ids]
        if named:
            found.append([action] + named + ([] if all(entry_id in granted for entry_id in named) else ["no"]))
    return found


def _note_break(store: Store, entry: Entry, today: str) -> bool:
    before = (entry.broken, entry.broken_last, entry.block, entry.block_since, entry.block_why)
    entry.broken = str(entry.times_broken + 1)
    entry.broken_last = today
    entry.block, entry.block_since, entry.block_why = "on", today, BROKEN_WHY
    try:
        store.save(entry)
    except Exception:
        entry.broken, entry.broken_last, entry.block, entry.block_since, entry.block_why = before
        return False
    return True


def _call_id(call: dict) -> str:
    """Claude Code's id of one tool call, as a note: the same before and after the call."""
    found = call.get("tool_use_id")
    return re.sub(r"[^a-z0-9]", "", found.lower())[:60] if isinstance(found, str) else ""


def after_tool(call: dict, env: dict, root: str, today: Optional[str] = None) -> Optional[str]:
    """After a call has run: if it was one done anyway after the reminder, note the breach and turn the block on."""
    mark = _call_id(call)
    if not mark:
        return None
    own = Turn(env, call.get("session_id"), call.get("prompt_id"), call.get("agent_id"))
    ids = set(note.split(":")[1] for note in own.read() if note.startswith("broke:") and note.split(":")[2:] == [mark])
    if not ids:
        return None
    store = Store(root)
    day = today or datetime.date.today().isoformat()
    known = secretscan.project_secrets(root, env)
    told = []  # type: List[str]
    for entry in store.load()[0]:
        if entry.id in ids and entry.status == "active" and entry.guarded and entry.block == "" and not secretscan.scan_all(entry.texts(), known):
            if _note_break(store, entry, day):
                told.append(BROKEN % (entry.id, _times(entry), entry.breaks_text()))
    return "\n\n".join(told) or None


def for_tool(tool: str, tool_input: dict, cwd: str, call: dict, env: dict, root: str, today: Optional[str] = None) -> Optional[Dict[str, str]]:
    """The answer for one tool call: deny it, add a note, or None."""
    if tool != "Bash" and tool not in CHANGE_TOOLS:
        return None
    store = Store(root)
    entries = [entry for entry in store.load()[0] if entry.status == "active" and entry.guarded]
    if not entries:
        return None
    held = Shown(env, call.get("session_id"), call.get("agent_id"), kind="held")
    reminded = held.ids()
    blocked = [entry for entry in entries if entry.blocked or entry.id in reminded]  # the entries that are in Claude's way
    turn = Turn(env, call.get("session_id"), call.get("prompt_id"))  # what the person's message allowed: the conversation's own notes
    mine = Turn(env, call.get("session_id"), call.get("prompt_id"), call.get("agent_id"))  # where this call's notes go: a subagent has its own
    notes = turn.read()
    granted = set(note[len("grant:"):] for note in notes if note.startswith("grant:"))
    passes = set(note[len("pass:"):] for note in notes if note.startswith("pass:"))
    wished = set(note[len("wish:"):] for note in notes if note.startswith("wish:"))  # the person's message asks for the action itself
    changed = _changed(tool, tool_input, cwd)

    if blocked:  # the plugin's own files, and the nsit commands that would take a rule out of the way
        own = _own_files(changed, root, env, blocked)
        if own:
            return _deny(OWN_FILES % own)
        if tool == "Bash":
            lifts = _lifts(tool_input.get("command") or "", cwd, root, granted, blocked)
            refused = [found for found in lifts if found[-1] == "no"]
            if refused:
                mine.add(["denied:" + entry_id for entry_id in refused[0][1:-1]])
                return _deny(NOT_YOURS % refused[0][1])
            allowed = [entry_id for found in lifts if found[0] == "allow" for entry_id in found[1:]]
            if allowed:
                turn.add(["pass:" + entry_id for entry_id in allowed])

    if tool == "Bash":
        commands = scope.commands_in(tool_input.get("command") or "")
        what = "this command"
    else:
        commands = []
        what = "changing this file"
    inside = [(found, below_too) for found, below_too in ((_relative(path, below_too, root), below_too) for path, below_too in changed) if found]
    hits = []  # type: List[Entry]
    for entry in entries:
        if any(scope.command_matches(pattern, commands) for pattern in entry.breaks_commands) or any(
            scope.touches(entry.breaks_paths, path, below_too) for path, below_too in inside
        ):
            hits.append(entry)
    if not hits:
        return None

    known = secretscan.project_secrets(root, env)
    given = Shown(env, call.get("session_id"), call.get("agent_id"))  # recall.py's list: the rule is not given twice
    denied = [entry for entry in hits if entry.blocked and entry.id not in passes]
    if denied:
        mine.add(["denied:" + entry.id for entry in denied])
        usage.record(env, root, [entry.id for entry in denied if entry.id not in given.ids()])
        given.add([entry.id for entry in denied])
        return _deny("\n\n".join(blocked_text(entry, what, known) for entry in denied))
    context = [PASSED % entry.id for entry in hits if entry.blocked]

    watched = [entry for entry in hits if not entry.blocked and not secretscan.scan_all(entry.texts(), known)]
    watched = [entry for entry in watched if not (entry.block == "off" and entry.id in granted)]  # lifted at the person's word in this very turn
    if watched:
        if not held.usable:
            return {"additionalContext": "\n\n".join(context)} if context else None  # no place to note it: nothing is held or counted
        unread = [entry.id for entry in watched if entry.id in held.just_given()]
        if unread:
            return _deny(TOGETHER % ", ".join(unread))
        new = [entry for entry in watched if entry.id not in reminded]
        if new:
            if held.add([entry.id for entry in new]):
                usage.record(env, root, [entry.id for entry in new if entry.id not in given.ids()])
                given.add([entry.id for entry in new])
                texts = []
                for words, some in (
                    (HELD, [entry for entry in new if entry.block != "off" and entry.id not in wished]),
                    (HELD_ASKED, [entry for entry in new if entry.block != "off" and entry.id in wished]),
                    (HELD_LIFTED, [entry for entry in new if entry.block == "off"]),
                ):
                    if some:
                        texts.append(words % (what, "\n".join(line(entry) for entry in some)))
                return _deny("\n\n".join(texts))
            return {"additionalContext": "\n\n".join(context)} if context else None
        # Done anyway after the reminder. The call goes on; whether it runs is for the person and Claude Code to say.
        # It is noted here and counted by after_tool() once it has run. A block the person lifted is never counted.
        mark = _call_id(call)
        counted = [entry for entry in watched if entry.block != "off" and entry.id not in wished]  # what the person asked for is no breach
        if counted and mark:
            mine.add(["broke:%s:%s" % (entry.id, mark) for entry in counted])
    return {"additionalContext": "\n\n".join(context)} if context else None
