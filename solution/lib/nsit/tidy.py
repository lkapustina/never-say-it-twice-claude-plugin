"""What there is to tidy between the memory and the project's instruction files.

Used by the session-start index (a few lines under "Needs attention") and by `nsit tidy` (all of
it). It only finds and words things; nothing is changed here. Found by word overlap, so each
note is something to look at, not a verdict: Claude reads the line and decides.

  repeat   a line of an instruction file is on the subject of an active entry, in nearly the same
           words: it says the same thing a second time, or it contradicts the entry
  ended    a line still says, in nearly the same words, what an entry said that ended lately
  twice    two lines of the instruction files say the same thing
  budget   an instruction file has more lines than such a file should have
  alike    two active entries are on the same subject
"""
import datetime
import time
from typing import List, Sequence, Set

from . import dedupe, instructions
from .store import Entry

ENDED_DAYS = 30  # an entry that ended longer ago than this is no longer held against a line
MOST_SECONDS = 0.5
NEAR = ("same", "alike")


class Note(object):
    def __init__(self, kind: str, text: str) -> None:
        self.kind = kind
        self.text = text


def _lately(entry: Entry, today: str) -> bool:
    try:
        ended = datetime.date(int(entry.ended[:4]), int(entry.ended[5:7]), int(entry.ended[8:10]))
        now = datetime.date(int(today[:4]), int(today[5:7]), int(today[8:10]))
    except ValueError:
        return False
    return 0 <= (now - ended).days <= ENDED_DAYS


def look(files: instructions.Files, entries: Sequence[Entry], today: str, seconds: float = MOST_SECONDS, wide: bool = False) -> List[Note]:
    """Everything worth a look, the most telling first. Stops early, with what it has, when it takes too long.

    With `wide`, lines that are only on the same subject as an active entry are added (kind "subject"):
    more to read, and about one in three is about something else.
    """
    notes = []  # type: List[Note]
    deadline = time.monotonic() + seconds
    active = [entry for entry in entries if entry.status == "active"]
    taken = set()  # type: Set[str]  # the lines already spoken of
    if files:
        by_word = {}  # type: dict  # word -> the lines that have it: only those are compared with an entry
        for line in files.lines:
            for word in line.words:
                by_word.setdefault(word, []).append(line)
        groups = (
            ("repeat", active, "`%s` says the same as entry `%s`, or contradicts it: \"%s\""),
            ("ended", [entry for entry in entries if entry.status in ("retired", "expired") and _lately(entry, today)],
             "`%s` still says what entry `%s` said, which ended on %s: \"%s\""),
        )
        for kind, group, words in groups:
            for entry in group:
                if time.monotonic() > deadline:
                    break
                wanted = instructions.subject_words(entry.rule)
                if not any(word in by_word for word in wanted):
                    continue
                for found in instructions.for_entry(files, entry):
                    if found.near in NEAR and found.line.place not in taken:
                        taken.add(found.line.place)
                        fields = (found.line.place, entry.id) + ((entry.ended,) if kind == "ended" else ()) + (found.line.quoted(),)
                        notes.append(Note(kind, words % fields))
        if wide:
            for entry in active:
                if time.monotonic() > deadline:
                    break
                for found in instructions.for_entry(files, entry):
                    if found.line.place not in taken:
                        taken.add(found.line.place)
                        notes.append(Note("subject", "`%s` is on the subject of entry `%s`; check that the two agree: \"%s\"" % (found.line.place, entry.id, found.line.quoted())))
        if time.monotonic() <= deadline:
            for one, other in files.twice(wide):
                if one.place not in taken and other.place not in taken:
                    notes.append(Note("twice", "`%s` and `%s` say the same thing: \"%s\"" % (one.place, other.place, one.quoted())))
        for name, count in files.over_budget():
            notes.append(Note("budget", "`%s` has %d lines; such a file works best under %d, where every line earns its place" % (name, count, instructions.BUDGET_LINES)))
    for first in range(len(active)):
        if time.monotonic() > deadline:
            break
        for second in range(first + 1, len(active)):
            if dedupe.alike(active[first].rule, active[second].rule):
                notes.append(Note("alike", "entries `%s` and `%s` are on the same subject: \"%s\" and \"%s\"" % (
                    active[first].id, active[second].id, active[first].rule[:60], active[second].rule[:60])))
    return notes


HOW = (
    "The project's instructions are in two places, this memory and the instruction files, and must not say two "
    "different things, or one thing twice. For each line above: read it, then remove or shorten the line in the file "
    "with the Edit tool, or change the entry (`nsit update`, `supersede`, `retire`), whichever keeps the instruction "
    "in one place and true. Leave alone what turns out to be about something else. An entry that has not come up for a "
    "month is a candidate only: propose retiring it, and do it when the person agrees. Tell the person in one line per change."
)
