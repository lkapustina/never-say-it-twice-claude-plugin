"""When an entry ends by itself.

Three kinds of "until":

  a day        `until: "2026-12-11"`: the entry holds through that day. Once the day has passed,
               the plugin ends the entry.
  a check      `until_check: "branch redesign"`, `"tag v2.0"`, `"path docs/api-v2.md"`,
               `"gone src/legacy"`: a condition the plugin can see for itself on this machine.
               When it is met, the plugin ends the entry.
  words        `until: "the client signs off"`: only a person can tell. The entry stays until it
               is ended with `nsit retire`. When the person's message reads as if it has
               happened, said() finds the entry so that Claude can be asked to check.

Ending is done at the start of a session and when the person sends a message. An ended entry
keeps its file, with `status: expired`, the day and the reason.
"""
import datetime
import math
import os
import re
from typing import List, Optional, Sequence, Set, Tuple

from . import gitlocal, secretscan
from .store import Entry, Store, is_date, parse_check

_DAY = re.compile(r"^\s*(\d{4}-\d{2}-\d{2})\s*\.?\s*$")
_A_DAY_INSIDE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def day_of(until: str) -> str:
    """The day an `until` names, when it is a day and nothing else. "" otherwise."""
    match = _DAY.match(until)
    return match.group(1) if match and is_date(match.group(1)) else ""


def day_inside(until: str) -> str:
    """A day written inside other words: the plugin does not act on that one."""
    match = _A_DAY_INSIDE.search(until)
    return match.group(0) if match and not day_of(until) and is_date(match.group(0)) else ""


def weekday(day: str) -> str:
    return WEEKDAYS[datetime.date(int(day[:4]), int(day[5:7]), int(day[8:])).weekday()]


def ends_by_itself(entry: Entry) -> bool:
    return bool(day_of(entry.until) or parse_check(entry.until_check))


def in_words(kind: str, name: str) -> str:
    """A check as the words that go in `until` when the person gave none."""
    if kind == "branch":
        return "the branch %s is merged or gone" % name
    if kind == "tag":
        return "the tag %s exists" % name
    if kind == "path":
        return "%s exists" % name
    return "%s is gone" % name


def _exists(root: str, path: str) -> bool:
    return os.path.lexists(os.path.join(root, *path.split("/")))


def check_met(check: Tuple[str, str, str], root: str, env: dict) -> Tuple[Optional[bool], str]:
    """(met, what was found). `met` is None when it cannot be told here, and then nothing is ended."""
    kind, name, commit = check
    if kind == "path":
        return (True, "%s exists" % name) if _exists(root, name) else (False, "%s is not there" % name)
    if kind == "gone":
        return (False, "%s is still there" % name) if _exists(root, name) else (True, "%s is gone" % name)
    if kind == "tag":
        found = gitlocal.tag_exists(root, env, name)
        if found is None:
            return None, "git cannot be asked here"
        return (True, "the tag %s exists" % name) if found else (False, "there is no tag %s" % name)
    state, into = gitlocal.branch_state(root, env, name, commit)
    if state is None:
        return None, "git cannot tell here what became of the branch %s" % name
    if state == "merged":
        return True, "the branch %s is merged into %s" % (name, into)
    if state == "gone":
        return True, "the branch %s is gone" % name
    return False, "the branch %s is not merged" % name


def reached(entry: Entry, root: str, env: dict, today: str) -> str:
    """Why the entry has ended, as the end of a sentence. "" when it has not."""
    day = day_of(entry.until)
    if day and day < today:
        return "its end date, %s, has passed" % day
    check = parse_check(entry.until_check)
    if check:
        met, found = check_met(check, root, env)
        if met:
            return found
    return ""


class Ended(object):
    """One entry whose end has come: ended by the plugin, or, when its file could not be written, still open."""

    def __init__(self, entry: Entry, reason: str, problem: str = "") -> None:
        self.entry = entry
        self.reason = reason
        self.problem = problem


def end_reached(store: Store, entries: Sequence[Entry], env: dict, today: str, known: Optional[Sequence[secretscan.Known]] = None) -> List[Ended]:
    """End every active entry of `entries` whose day has passed or whose check is met."""
    found = []  # type: List[Ended]
    for entry in entries:
        if entry.status != "active" or not ends_by_itself(entry):
            continue
        try:
            reason = reached(entry, store.root, env, today)
        except Exception:
            reason = ""
        if not reason:
            continue
        if known is None:
            known = secretscan.project_secrets(store.root, env)
        if secretscan.scan_all(entry.texts(), known):
            continue  # a file that holds a secret is never written again; the index names it to the person
        before = (entry.status, entry.ended, entry.ended_why)
        entry.status, entry.ended, entry.ended_why = "expired", today, "Ended by the plugin: %s." % reason
        try:
            store.save(entry)
        except Exception as error:
            entry.status, entry.ended, entry.ended_why = before
            found.append(Ended(entry, reason, "%s" % error or type(error).__name__))
            continue
        found.append(Ended(entry, reason))
    return found


# --- a condition in words, and a message that reads as if it has happened ---------------------

_STOP = frozenset(
    """
    a an the this that these those it its is are was were be been being has have had do does did
    of in on at to for by with from into onto up out and or but as so than then there here
    we they he she you i our their his her my your us them
    when until till once after before while will would can could should may might must
    not no all any some every each
    """.split()
)
# Words that say little about which thing is meant: they count only when nothing else is left.
_WEAK = frozenset("branch pr pull request ticket issue task work project team feature change version new old".split())
_NOT_YET = re.compile(
    r"(?i)(?<![A-Za-z])(?:not|never|no|until|till|once|when|whenever|after|before|if|unless|as\s+soon\s+as|will|won['’]?t|going\s+to|gonna"
    r"|wait(?:ing|s)?|should|would|could|might|may|expect(?:ed|ing|s)?|plan(?:ned|ning|s)?|hop(?:e|es|ing)|still|yet|soon|almost|nearly"
    r"|about\s+to|tomorrow|next|whether|let\s+me\s+know|tell\s+me)(?![A-Za-z])|n['’]t(?![A-Za-z])"
)
_HAPPENED = re.compile(
    r"(?i)(?<![A-Za-z])(?:is|are|was|were|has|have|had|got|been|just|now|already|done|finished|over|complete|live|out|gone|went|came|did"
    r"|[a-z]{3,}ed)(?![A-Za-z])"
)
_SENTENCE = re.compile(r"[^.!?\n;]+[.!?]?")


def _stem(word: str) -> str:
    """merged, merges, merging and merge all read as one word."""
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3 and not word.endswith("ss"):
            word = word[: -len(ending)]
            break
    if len(word) > 3 and word[-1] == word[-2] and word[-1] not in "aeiouls":
        word = word[:-1]  # shipp(ed)
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def _stems(text: str) -> List[str]:
    return [_stem(word) for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 1]


def key_words(until: str) -> List[str]:
    """The words of a condition that say which thing it is about."""
    stop = frozenset(_stem(word) for word in _STOP) | _STOP
    weak = frozenset(_stem(word) for word in _WEAK)
    words = []  # type: List[str]
    for word in _stems(until):
        if word not in stop and word not in words:
            words.append(word)
    strong = [word for word in words if word not in weak]
    return strong or words


def _statements(message: str) -> List[Set[str]]:
    """The words of each sentence that says something has happened: no question, no plan, no "not yet"."""
    found = []  # type: List[Set[str]]
    for match in _SENTENCE.finditer(message):
        sentence = match.group(0)
        if not sentence.endswith("?") and not _NOT_YET.search(sentence) and _HAPPENED.search(sentence):
            found.append(set(_stems(sentence)))
    return found


def _in_one(statements: Sequence[Set[str]], until: str) -> bool:
    wanted = key_words(until)
    if not wanted:
        return False
    need = len(wanted) if len(wanted) <= 2 else int(math.ceil(0.6 * len(wanted)))
    return any(sum(1 for word in wanted if word in words) >= need for words in statements)


def reads_as_happened(until: str, message: str) -> bool:
    """Whether one sentence of the message says, in the past or the present, what the condition waits for."""
    return _in_one(_statements(message), until)


def said(message: str, entries: Sequence[Entry]) -> List[Entry]:
    """The active entries whose condition in words the message seems to say has happened."""
    waiting = [entry for entry in entries if entry.status == "active" and entry.until and not day_of(entry.until)]
    if not waiting:
        return []
    statements = _statements(message)
    return [entry for entry in waiting if _in_one(statements, entry.until)] if statements else []
