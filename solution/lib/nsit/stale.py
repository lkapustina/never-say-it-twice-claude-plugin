"""Finds what no longer fits the code: entries whose paths match no file, and file paths that
the project's CLAUDE.md names and that are not there any more.

Where git shows that the files were renamed, the new place is named too. Nothing is changed
here: the session-start index marks what was found, and Claude updates or ends the entry with
`nsit`, or proposes an edit of CLAUDE.md to the person. The plugin never edits CLAUDE.md.

A path that matched no file when its entry was written (`paths_to_come`) is left alone: that
entry is about files yet to come.
"""
import os
import re
import time
from typing import Callable, Dict, List, Optional, Pattern, Sequence, Tuple

from . import gitlocal, scope
from .store import STORE_DIR, Entry, inside_path

# Folders that are not walked into when looking for a match: other people's code and caches.
SKIP = frozenset(".git node_modules .venv venv __pycache__ .tox .mypy_cache .pytest_cache .next .nuxt .cache .idea .vscode".split())
MOST_FILES = 60000
WALK_SECONDS = 2.0
ALL_SECONDS = 8.0
MOST_PLACES = 3
MOST_NAMED = 200
CLAUDE_MD = ("CLAUDE.md", ".claude/CLAUDE.md")
_CLAUDE_MD_LIMIT = 200 * 1024
_BETWEEN = re.compile(r"[\s`'\"()\[\]<>{}|,;=*!?#]+")
_LINE_NUMBER = re.compile(r":\d+(?::\d+)?$")
_PATH_CHARS = re.compile(r"^[A-Za-z0-9_.@+~-][A-Za-z0-9_./@+~-]*$")


def _exists(root: str, path: str) -> bool:
    return os.path.lexists(os.path.join(root, *path.split("/")))


def unmatched(patterns: Sequence[str], root: str, seconds: float = WALK_SECONDS, most: int = MOST_FILES) -> List[str]:
    """Those of `patterns` that match no file or folder of the project.

    A pattern that could not be settled, because the project is too large to walk in the time
    there is, counts as matching.
    """
    dead = []  # type: List[str]
    waiting = {}  # type: Dict[str, Pattern]
    for pattern in patterns:
        regex = scope.path_regex(pattern)
        _text, anchored, parts = scope.path_parts(pattern)
        if regex is None or not parts or pattern in waiting or pattern in dead:
            continue
        plain = "/".join(parts)
        if not scope.has_wildcard(plain):
            if _exists(root, plain):
                continue
            if anchored:
                dead.append(pattern)
                continue
        waiting[pattern] = regex
    if not waiting:
        return dead
    deadline = time.monotonic() + seconds
    seen = 0
    for folder, folders, files in os.walk(root):
        inside = "" if folder == root else os.path.relpath(folder, root).replace(os.sep, "/") + "/"
        for name in folders + files:
            for pattern in [pattern for pattern, regex in waiting.items() if regex.match(inside + name)]:
                del waiting[pattern]
        if not waiting:
            return dead
        seen += len(folders) + len(files)
        if seen > most or time.monotonic() > deadline:
            return dead  # too large to tell: what is left counts as matching
        folders[:] = sorted(name for name in folders if name not in SKIP and not (inside == "" and name == STORE_DIR))
    return dead + list(waiting)


def pathspecs(pattern: str) -> List[str]:
    """A path glob of an entry as what git is asked about."""
    _text, anchored, parts = scope.path_parts(pattern)
    if not parts:
        return []
    plain = "/".join(parts)
    if anchored and not scope.has_wildcard(plain):
        return [":(literal)" + plain]
    start = ":(glob)" if anchored else ":(glob)**/"
    return [start + plain, start + plain + "/**"]


class Finding(object):
    """One path that is not there: a glob of an entry, or a path CLAUDE.md names."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.was_there = None  # type: Optional[bool]  # None: git cannot tell
        self.moved_to = []  # type: List[str]

    def text(self) -> str:
        """`src/api/**` (git shows it moved to `src/http`)"""
        if self.moved_to:
            return "`%s` (git shows it moved to %s)" % (self.path, ", ".join("`%s`" % place for place in self.moved_to))
        if self.was_there is False:
            return "`%s` (git has never had a file there)" % self.path
        return "`%s`" % self.path


def _new_place(old: str, new: str, base: str) -> str:
    """Where the folder `base` went, judged from one renamed file below it."""
    if base and (old == base or old.startswith(base + "/")):
        tail = old[len(base):]
        if not tail:
            return new
        if new.endswith(tail) and len(new) > len(tail):
            return new[: len(new) - len(tail)]
    return new


class History(object):
    """What git knows about paths that are gone: asked once for all of them."""

    def __init__(self, root: str, env: dict, specs: Sequence[str], deadline: float) -> None:
        self.root = root
        self.env = env
        self.deadline = deadline
        self.recent = gitlocal.not_committed(root, env)
        self.deleted = gitlocal.deleted_in_history(root, env, list(specs)) if specs and self.recent is not None else None
        self._renames = {}  # type: Dict[str, List[Tuple[str, str]]]

    def _renamed_in(self, commit: str) -> List[Tuple[str, str]]:
        if commit not in self._renames:
            late = time.monotonic() > self.deadline or len(self._renames) >= 6
            self._renames[commit] = [] if late else gitlocal.renamed_in(self.root, self.env, commit)
        return self._renames[commit]

    def fill(self, finding: Finding, matches: Callable[[str], bool], base: str) -> None:
        """Say whether the path was ever there, and where its files went."""
        if self.recent is None:
            return
        pairs = [(old, new) for old, new in self.recent if matches(old)]
        if not pairs:
            if self.deleted is None:
                return
            commit = next((commit for commit, path in self.deleted if matches(path)), "")
            if not commit:
                finding.was_there = False
                return
            pairs = [(old, new) for old, new in self._renamed_in(commit) if matches(old)]
        finding.was_there = True
        for old, new in pairs:
            place = _new_place(old, new, base) if new else ""
            if place and place not in finding.moved_to and _exists(self.root, place):
                finding.moved_to.append(place)
        if len(finding.moved_to) > MOST_PLACES:
            finding.moved_to = finding.moved_to[:MOST_PLACES]


def named_paths(text: str) -> List[Tuple[str, bool]]:
    """The file paths a CLAUDE.md names: (path from the project's top, whether it is written like a file or folder)."""
    found = []  # type: List[Tuple[str, bool]]
    seen = set()
    for word in _BETWEEN.split(text):
        if "://" in word or word.startswith(("http", "www.", "//", "/", "~")):
            continue
        word = _LINE_NUMBER.sub("", word.rstrip(".:"))
        if word.startswith("@"):
            word = word[1:]
        explicit = word.startswith("./")
        folder = word.endswith("/")
        path = inside_path(word)
        if not path or path in seen or len(path) > 200 or not _PATH_CHARS.match(path):
            continue
        if not explicit and "/" not in path and not folder:
            continue  # one bare word: a command or a name as likely as a file
        if not re.search(r"[A-Za-z]", path) or re.match(r"^[\d/.-]+$", path):
            continue
        seen.add(path)
        found.append((path, explicit or folder or re.search(r"\.[A-Za-z0-9]{1,8}$", path) is not None))
        if len(found) >= MOST_NAMED:
            break
    return found


def _claude_md_missing(root: str) -> List[Tuple[str, str, bool]]:
    """(the CLAUDE.md, a path it names that is not there, written like a file) for each such path."""
    missing = []  # type: List[Tuple[str, str, bool]]
    for name in CLAUDE_MD:
        path = os.path.join(root, *name.split("/"))
        try:
            if os.path.getsize(path) > _CLAUDE_MD_LIMIT:
                continue
            with open(path, encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        for named, like_a_file in named_paths(text):
            if not _exists(root, named) and named not in [item[1] for item in missing]:
                missing.append((name, named, like_a_file))
    return missing


def look(entries: Sequence[Entry], root: str, env: dict) -> Tuple[List[Tuple[Entry, List[Finding]]], List[Tuple[str, Finding]]]:
    """(entries with paths that match no file, paths CLAUDE.md names that are gone)."""
    deadline = time.monotonic() + ALL_SECONDS
    asked = []  # type: List[Tuple[Entry, List[str]]]
    for entry in entries:
        patterns = [pattern for pattern in entry.paths if pattern not in entry.paths_to_come]
        if entry.status == "active" and patterns:
            asked.append((entry, patterns))
    every = []  # type: List[str]
    for _entry, patterns in asked:
        every += [pattern for pattern in patterns if pattern not in every]
    dead = set(unmatched(every, root)) if every else set()  # the project is walked once for all of them
    stale = []  # type: List[Tuple[Entry, List[Finding]]]
    for entry, patterns in asked:
        if any(pattern in dead for pattern in patterns):
            stale.append((entry, [Finding(pattern) for pattern in patterns if pattern in dead]))
    missing = _claude_md_missing(root)
    if not stale and not missing:
        return [], []
    specs = []  # type: List[str]
    for _entry, findings in stale:
        for finding in findings:
            specs += pathspecs(finding.path)
    specs += [":(literal)" + path for _name, path, _like in missing]
    history = History(root, env, specs[:400], deadline)
    for _entry, findings in stale:
        for finding in findings:
            regex = scope.path_regex(finding.path)
            _text, anchored, parts = scope.path_parts(finding.path)
            base = scope.static_prefix("/".join(parts)) if anchored else ""
            history.fill(finding, lambda path, regex=regex: regex is not None and regex.match(path) is not None, base)
    gone = []  # type: List[Tuple[str, Finding]]
    for name, path, like_a_file in missing:
        finding = Finding(path)
        history.fill(finding, lambda old, path=path: old == path or old.startswith(path + "/"), path)
        if finding.was_there is None:
            # No git to ask: only a path that is written like a file, in a folder that is there, is worth a line.
            finding.was_there = like_a_file and "/" in path and os.path.isdir(os.path.join(root, path.split("/")[0]))
        if finding.was_there:
            gone.append((name, finding))
    return stale, gone
