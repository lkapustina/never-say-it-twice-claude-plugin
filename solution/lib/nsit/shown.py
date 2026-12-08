"""What the hooks remember about a session, so that an entry comes up once and not at every call.

Small files per session, kept outside the project and outside the memory folder: in the
plugin's own data folder (CLAUDE_PLUGIN_DATA) when Claude Code names one, otherwise in a folder
of the user's own under the system's temporary folder. Files of sessions long gone are removed
when a session starts.

  <session>[.<agent>][.<kind>].ids   entry ids, one per line: every entry given so far (Shown).
                                     Kinds: none (entries brought up), `until` (asked about),
                                     `held` (held back because the action breaks the entry),
                                     `fails` (a hash per program whose failure was asked about).
                                     `index` (the entries listed in this session's index: a
                                     command an entry of that list applies to is not held back),
                                     `spoken` (entries a message of the person named),
                                     `saved.<entry id>` (one file per entry this session saved
                                     itself with `nsit add`, `update` or `supersede`, holding
                                     that id: the file's time is the time of the save).
  <session>[...].last                the ones given most recently
  <session>[.<agent>].turn           notes about the turn in progress (Turn): its id from Claude
                                     Code, `grant:<entry id>`, `pass:<entry id>`, `wish:<entry id>`,
                                     `denied:<entry id>`, `broke:<entry id>:<id of the tool call>`,
                                     `fail:`, `soft:` or `lesson:<hash>[:<program name>]`,
                                     `ok:<hash>`, `edit`, `ran`, `rec`, `asked`

Nothing of what was said, of a command line or of a command's output is ever written here:
ids, hashes and plain program names only.
"""
import os
import re
import stat
import tempfile
import time
from typing import Iterable, List, Optional, Set

from .store import ID_RE, STORE_DIR

FOLDER = "sessions"
ENDING = ".ids"
LATEST = ".last"
TURN = ".turn"
TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9:_-]{0,139}$")
KEEP_SECONDS = 14 * 24 * 3600
# Calls that Claude sends in one go are checked within moments of each other, before Claude has
# read the answer to any of them. An entry given less than this long ago has not been read yet.
# Kept well under the time Claude needs to answer (a second or more), so that a call Claude
# makes again after reading the entry is never taken for one of those.
MOMENT_SECONDS = 0.5
_UNSAFE = re.compile(r"[^A-Za-z0-9_-]")


def _mine(path: str) -> bool:
    """Make sure `path` is a real folder of this user that nobody else can write to."""
    try:
        if not os.path.isdir(path):
            os.makedirs(path, mode=0o700, exist_ok=True)
        found = os.lstat(path)
        if not stat.S_ISDIR(found.st_mode):
            return False
        if hasattr(os, "getuid"):
            if found.st_uid != os.getuid():
                return False
            if found.st_mode & 0o022:
                os.chmod(path, 0o700)
    except OSError:
        return False
    return os.access(path, os.W_OK | os.X_OK)


def folder(env: dict, part: str = FOLDER) -> Optional[str]:
    """The folder that holds the session files (or another `part` of the plugin's notes), made if need be.

    None when there is no safe place. Claude Code names the plugin's data folder to hooks; the
    SessionStart hook passes it on to the session's `nsit` calls as NSIT_PLUGIN_DATA.
    """
    places = []  # type: List[str]
    for name in ("CLAUDE_PLUGIN_DATA", "NSIT_PLUGIN_DATA"):
        data = env.get(name)
        if data and os.path.isabs(data) and data not in places:
            places.append(data)
    user = str(os.getuid()) if hasattr(os, "getuid") else _UNSAFE.sub("_", env.get("USERNAME") or env.get("USER") or "user")
    places.append(os.path.join(env.get("TMPDIR") or tempfile.gettempdir(), "never-say-it-twice-" + user))
    for place in places:
        if STORE_DIR in os.path.normpath(place).split(os.sep):
            continue  # never inside a project's memory
        if _mine(place) and _mine(os.path.join(place, part)):
            return os.path.join(place, part)
    return None


def _name(text: object) -> str:
    return _UNSAFE.sub("_", text if isinstance(text, str) else "")[:80]


class Shown(object):
    """The ids of the entries already given in one session (or to one subagent of it)."""

    def __init__(self, env: dict, session_id: object, agent_id: object = "", kind: str = "") -> None:
        self.path = None  # type: Optional[str]
        session, agent = _name(session_id), _name(agent_id)
        where = folder(env) if session else None
        if where:
            self.path = os.path.join(where, session + ("." + agent if agent else "") + ("." + kind if kind else "") + ENDING)

    @property
    def usable(self) -> bool:
        return self.path is not None

    @property
    def _latest(self) -> str:
        return (self.path or "")[: -len(ENDING)] + LATEST

    @staticmethod
    def _read(path: str) -> Set[str]:
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                return set(line.strip() for line in handle if ID_RE.match(line.strip()))
        except OSError:
            return set()

    @staticmethod
    def _write(path: str, ids: Iterable[str], how: int) -> bool:
        text = "".join(entry_id + "\n" for entry_id in ids)
        try:
            handle = os.open(path, os.O_WRONLY | os.O_CREAT | how | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(text)
        except OSError:
            return False
        return True

    def ids(self) -> Set[str]:
        """Every entry given in this session so far."""
        return self._read(self.path) if self.path else set()

    def just_given(self, now: Optional[float] = None) -> Set[str]:
        """The entries given only a moment ago: Claude has not read them yet."""
        if self.path is None:
            return set()
        try:
            age = (time.time() if now is None else now) - os.lstat(self._latest).st_mtime
        except OSError:
            return set()
        return self._read(self._latest) if age < MOMENT_SECONDS else set()

    def put(self, ids: Iterable[str]) -> bool:
        """Make these ids the whole list, as of now."""
        if self.path is None:
            return False
        return self._write(self.path, [entry_id for entry_id in ids if ID_RE.match(entry_id)], os.O_TRUNC)

    def age(self, now: Optional[float] = None) -> Optional[float]:
        """How many seconds ago the list was last written. None when there is none."""
        if self.path is None:
            return None
        try:
            return (time.time() if now is None else now) - os.lstat(self.path).st_mtime
        except OSError:
            return None

    def add(self, ids: Iterable[str]) -> bool:
        """Note these ids as given. False when that could not be written down."""
        if self.path is None:
            return False
        new = [entry_id for entry_id in ids if ID_RE.match(entry_id)]
        moment = sorted(self.just_given() | set(new))
        if not self._write(self.path, new, os.O_APPEND):
            return False
        self._write(self._latest, moment, os.O_TRUNC)
        return True


class Turn(object):
    """Notes about the turn in progress: one short token per line, in the order they were made.

    The first line names the turn (Claude Code's id for the person's message). Notes of another
    turn are never read: a grant or a pass ends with its turn even if nothing clears it.
    """

    def __init__(self, env: dict, session_id: object, turn_id: object = "", agent_id: object = "") -> None:
        self.path = None  # type: Optional[str]
        session, agent = _name(session_id), _name(agent_id)
        where = folder(env) if session else None
        if where:
            self.path = os.path.join(where, session + ("." + agent if agent else "") + TURN)
        self.head = "turn:" + (_name(turn_id).lower() or "none")

    @property
    def usable(self) -> bool:
        return self.path is not None

    def _lines(self) -> List[str]:
        if self.path is None:
            return []
        try:
            with open(self.path, encoding="utf-8", errors="replace") as handle:
                return [line.strip() for line in handle if TOKEN_RE.match(line.strip())]
        except OSError:
            return []

    def _write(self, tokens: Iterable[str], how: int) -> bool:
        if self.path is None:
            return False
        text = "".join(token + "\n" for token in tokens if TOKEN_RE.match(token))
        try:
            handle = os.open(self.path, os.O_WRONLY | os.O_CREAT | how | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                stream.write(text)
        except OSError:
            return False
        return True

    def read(self) -> List[str]:
        """The notes of this turn, oldest first. Empty when the file is another turn's."""
        lines = self._lines()
        return lines[1:] if lines[:1] == [self.head] else []

    def before(self) -> List[str]:
        """The notes that are there, whichever turn made them: for the first look in a new turn."""
        return self._lines()[1:]

    def start(self, tokens: Iterable[str] = ()) -> bool:
        """Begin the notes of this turn; what an earlier turn noted is gone."""
        return self._write([self.head] + list(tokens), os.O_TRUNC)

    def add(self, tokens: Iterable[str]) -> bool:
        """Add notes to this turn. False when they could not be written down."""
        tokens = [token for token in tokens if TOKEN_RE.match(token)]
        if self._lines()[:1] != [self.head]:
            return self.start(tokens)
        return self._write(tokens, os.O_APPEND)


SAVED = "saved"


def note_saved(env: dict, session_id: object, ids: Iterable[str]) -> bool:
    """Note that this session has just saved these entries itself. One small file each, so that each keeps its own time."""
    done = True
    for entry_id in ids:
        if ID_RE.match(entry_id):
            done = Shown(env, session_id, kind=SAVED + "." + entry_id).put([entry_id]) and done
    return done


def saved_lately(env: dict, session_id: object, seconds: float, now: Optional[float] = None) -> Set[str]:
    """The entries this session saved itself no longer than `seconds` ago."""
    session = _name(session_id)
    where = folder(env) if session else None
    if not where:
        return set()
    start, limit = session + "." + SAVED + ".", (time.time() if now is None else now) - seconds
    found = set()  # type: Set[str]
    try:
        names = os.listdir(where)
    except OSError:
        return found
    for name in names:
        entry_id = name[len(start):-len(ENDING)]
        if name.startswith(start) and name.endswith(ENDING) and ID_RE.match(entry_id):
            try:
                if os.lstat(os.path.join(where, name)).st_mtime >= limit:
                    found.add(entry_id)
            except OSError:
                pass
    return found


def forget(env: dict, session_id: object) -> None:
    """Start the session's list again: after a compaction or /clear nothing given before is in front of Claude."""
    session = _name(session_id)
    where = folder(env) if session else None
    if not where:
        return
    try:
        names = os.listdir(where)
    except OSError:
        return
    for name in names:
        if name.startswith(session + ".") and name.endswith((ENDING, LATEST)):
            try:
                os.unlink(os.path.join(where, name))
            except OSError:
                pass


def sweep(env: dict, now: Optional[float] = None) -> None:
    """Remove the files of sessions that ended long ago."""
    where = folder(env)
    if not where:
        return
    limit = (time.time() if now is None else now) - KEEP_SECONDS
    try:
        names = os.listdir(where)
    except OSError:
        return
    for name in names:
        path = os.path.join(where, name)
        try:
            if name.endswith((ENDING, LATEST, TURN)) and os.lstat(path).st_mtime < limit:
                os.unlink(path)
        except OSError:
            pass
