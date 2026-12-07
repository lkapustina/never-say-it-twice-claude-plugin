"""How often each entry comes up, so that one that never matters can be found.

An entry "comes up" when a hook gives it to Claude at a moment it applies: in full for a file, a
command or a task word, held back as a reminder, or as a block that denies a call. That is noted
at most once per session for each entry.

The notes are kept per project in the plugin's data folder, not in the entry files: those are
committed and should not change with every session. One small file per project, named by a hash
of the project's path, with nothing in it but entry ids, days and counts:

    since 2026-12-07                   the day counting began here
    run-tests-with-pnpm 2026-12-08     one line per time an entry came up ...
    run-tests-with-pnpm 2026-12-20 7   ... added up now and then: the last day and how often

Nothing is ended because of this. `nsit tidy` and the session-start index name the scoped
entries that have not come up for a while; Claude proposes, the person decides.
"""
import datetime
import hashlib
import os
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import shown
from .store import ID_RE, Entry, is_date

FOLDER = "projects"
ENDING = ".use"
IDLE_DAYS = 30
ADD_UP_FROM = 300  # lines
_LINE = re.compile(r"^([a-z0-9][a-z0-9-]{0,62}) (\d{4}-\d{2}-\d{2})(?: (\d{1,9}))?$")
_SINCE = re.compile(r"^since (\d{4}-\d{2}-\d{2})$")


def _path(env: dict, root: str) -> Optional[str]:
    where = shown.folder(env, FOLDER)
    if not where:
        return None
    key = hashlib.sha256(os.path.realpath(root).encode("utf-8", "replace")).hexdigest()[:16]
    return os.path.join(where, key + ENDING)


class Usage(object):
    """What is known about one project: since when it is counted, and for each entry how often and when last."""

    def __init__(self, since: str, counts: Dict[str, int], last: Dict[str, str], lines: int) -> None:
        self.since = since
        self.counts = counts
        self.last = last
        self.lines = lines


def read(env: dict, root: str) -> Optional[Usage]:
    """The notes of this project, or None when there are none (yet), or no place for them."""
    path = _path(env, root)
    if not path:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read(2 * 1024 * 1024)
    except OSError:
        return None
    since, counts, last, lines = "", {}, {}, 0  # type: str, Dict[str, int], Dict[str, str], int
    for line in text.split("\n"):
        lines += 1
        start = _SINCE.match(line)
        if start and is_date(start.group(1)):
            since = min(since, start.group(1)) if since else start.group(1)
            continue
        found = _LINE.match(line)
        if found and is_date(found.group(2)):
            entry_id, day = found.group(1), found.group(2)
            counts[entry_id] = counts.get(entry_id, 0) + int(found.group(3) or 1)
            last[entry_id] = max(last.get(entry_id, ""), day)
    return Usage(since, counts, last, lines) if since else None


def _append(path: str, lines: Iterable[str]) -> bool:
    try:
        handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write("".join(line + "\n" for line in lines))
    except OSError:
        return False
    return True


def record(env: dict, root: str, ids: Iterable[str], today: Optional[str] = None) -> None:
    """Note that these entries came up today. Never fails the caller."""
    try:
        path = _path(env, root)
        ids = [entry_id for entry_id in ids if ID_RE.match(entry_id)]
        if not path or not ids:
            return
        day = today or datetime.date.today().isoformat()
        start = [] if os.path.exists(path) else ["since " + day]
        _append(path, start + ["%s %s" % (entry_id, day) for entry_id in ids])
    except Exception:
        pass


def begin(env: dict, root: str, today: Optional[str] = None) -> None:
    """At the start of a session: begin counting for this project, and add the lines up when they have grown many."""
    try:
        path = _path(env, root)
        if not path:
            return
        day = today or datetime.date.today().isoformat()
        if not os.path.exists(path):
            _append(path, ["since " + day])
            return
        known = read(env, root)
        if known is None or known.lines < ADD_UP_FROM:
            return
        text = "since %s\n" % known.since + "".join("%s %s %d\n" % (entry_id, known.last[entry_id], known.counts[entry_id]) for entry_id in sorted(known.counts))
        temporary = path + ".new"
        handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    except Exception:
        pass


def _days_before(today: str, days: int) -> str:
    now = datetime.date(int(today[:4]), int(today[5:7]), int(today[8:10]))
    return (now - datetime.timedelta(days=days)).isoformat()


def idle(known: Optional[Usage], entries: Sequence[Entry], today: str, days: int = IDLE_DAYS) -> List[Tuple[Entry, int, str]]:
    """The scoped entries that have not come up for `days` days: (entry, how often it ever did, the last day or "").

    Only entries that are older than that, and only where counting began longer ago than that:
    otherwise there is nothing to judge by. Entries for everywhere are not judged: they are
    always in front of Claude.
    """
    if known is None or not is_date(today):
        return []
    limit = _days_before(today, days)
    if known.since > limit:
        return []
    found = []  # type: List[Tuple[Entry, int, str]]
    for entry in entries:
        if entry.status != "active" or not entry.scoped or entry.blocked:
            continue
        if max(entry.when, entry.updated or "") > limit:
            continue
        last = known.last.get(entry.id, "")
        if last <= limit:
            found.append((entry, known.counts.get(entry.id, 0), last))
    return found


def said(entry: Entry, count: int, last: str, since: str) -> str:
    """One candidate in words, for `nsit tidy`."""
    if count:
        return "entry `%s` last came up on %s (%d time%s in all): \"%s\"" % (entry.id, last, count, "" if count == 1 else "s", entry.rule[:70])
    return "entry `%s` has never come up since counting began on %s (written %s): \"%s\"" % (entry.id, since, entry.when, entry.rule[:70])
