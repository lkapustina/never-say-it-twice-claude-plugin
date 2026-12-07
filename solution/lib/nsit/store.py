"""The store: one markdown file per entry, in <project>/.never-say-it-twice/entries/<id>.md.

An entry is a block of `key: value` lines between two `---` lines, then optional free notes:

    ---
    id: run-tests-with-pnpm
    status: active
    rule: "Run the tests with pnpm test, never npm test."
    why: "The lockfile is pnpm's and npm rewrites it."
    who: "Ada Example"
    when: 2026-12-06
    applies: scoped
    commands: ["npm test"]
    until: ""
    source: "chat"
    ---

Text values are written as JSON strings and lists as JSON arrays, which is valid YAML too.
The reader is forgiving, so entries written by hand (bare text, comma-separated lists) load as well.

An entry ends in one of three ways, and keeps its file: `superseded` (a new entry replaced it),
`retired` (someone ended it) or `expired` (the plugin ended it because its `until` was reached).
Each has `ended: <day>`; the last two say why in `ended_why`.

`until` is a day (2026-12-20: the entry holds through that day) or words. `until_check` is a
condition the plugin can check by itself, on this machine:

    until_check: "branch redesign @3f2a1bc9d0e1"   the branch is merged into the main branch, or is gone
    until_check: "tag v2.0"                        the tag exists
    until_check: "path docs/api-v2.md"             the file or folder exists
    until_check: "gone src/legacy"                 the file or folder is gone

`paths_to_come` lists the `paths` that matched no file when the entry was written: the entry is
about files yet to come, so those are not reported as stale.

An entry can name the actions that break it. That is not the same as where it applies: a command
a rule applies to is often the right one to run.

    breaks_commands: ["npm install*"]    running this breaks the rule
    breaks_paths: ["generated/**"]       changing these files breaks the rule
    instead: "Run pnpm install."         what to do instead
    block: on                            the plugin denies these actions ("off": the person lifted it)
    block_since: 2026-12-07
    block_why: "Done again after the reminder in the same session."
    broken: 2                            how often the rule was broken
    broken_last: 2026-12-07              and on which day last
"""
import datetime
import json
import os
import re
import tempfile
import unicodedata
from typing import List, Optional, Tuple

STORE_DIR = ".never-say-it-twice"
ENTRIES_DIR = "entries"

STATUSES = ("active", "superseded", "retired", "expired")
LIST_FIELDS = ("paths", "commands", "tasks")  # where the entry applies
BREAK_LISTS = ("breaks_commands", "breaks_paths")  # the actions that break the entry
MORE_LISTS = ("paths_to_come",) + BREAK_LISTS
TEXT_FIELDS = ("rule", "why", "who", "until", "until_check", "source", "ended_why", "instead", "block_why")
PLAIN_FIELDS = ("id", "status", "when", "applies", "supersedes", "superseded_by", "updated", "ended", "block", "block_since", "broken", "broken_last")
BLOCKS = ("", "on", "off")

# Entries stay short: these are the most characters each text may have.
LIMITS = {"rule": 200, "why": 300, "who": 80, "until": 200, "until_check": 160, "source": 120, "ended_why": 300, "instead": 200, "block_why": 200}
MAX_ITEMS = 12
MAX_ITEM_LENGTH = 120
MAX_FILE_BYTES = 64 * 1024

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
CHECK_KINDS = ("branch", "tag", "path", "gone")
_REF_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/+@-]{0,99}$")
_TAG_RE = re.compile(r"^[A-Za-z0-9_*?][A-Za-z0-9._/+@*?-]{0,99}$")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,16}$")
_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):[ \t]*(.*)$")
_SLUG_SKIP = frozenset("a an the to of in on for and or with is are be".split())
_SLUG_NO_END = frozenset("this that it its do does not no if when then so than by at from as into".split())


def clean(text: object) -> str:
    """One line of text: every run of whitespace, line breaks included, becomes one space."""
    return " ".join(str(text).split())


def slug(text: str, words: int = 6, length: int = 48) -> str:
    """A short file-name-safe id made from the first words of a rule."""
    ascii_text = unicodedata.normalize("NFKD", text.replace("’", "'")).encode("ascii", "ignore").decode("ascii")
    parts = re.findall(r"[a-z0-9]+", ascii_text.lower().replace("'", ""))
    picked = [part for part in parts if part not in _SLUG_SKIP][:words] or parts[:words]
    while len(picked) > 1 and picked[-1] in _SLUG_NO_END:  # "use-bun-not-pnpm-npm", not "...-npm-this"
        picked.pop()
    return "-".join(picked)[:length].strip("-") or "entry"


def is_date(text: str) -> bool:
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return False
    try:
        datetime.date(int(text[:4]), int(text[5:7]), int(text[8:]))
    except ValueError:
        return False
    return True


def inside_path(text: str) -> Optional[str]:
    """`text` as a plain path below the project's top, with forward slashes. None when it is not one."""
    path = text.strip().replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    path = path.rstrip("/")
    if not path or path.startswith(("/", "~", "-")) or re.match(r"^[A-Za-z]:", path):
        return None
    if any(part in ("", ".", "..") for part in path.split("/")) or any(ord(char) < 32 for char in path):
        return None
    return path


def parse_check(text: str) -> Optional[Tuple[str, str, str]]:
    """An `until_check` value as (kind, name, commit). None when it is not one this version can check.

    The commit, for a branch only, is where the branch stood when the entry was written. It is how
    "the branch is gone" is told apart from "this copy of the repository never had the branch".
    """
    kind, _space, rest = text.strip().partition(" ")
    rest = rest.strip()
    if kind not in CHECK_KINDS or not rest:
        return None
    if kind in ("path", "gone"):
        path = inside_path(rest)
        return (kind, path, "") if path and len(path) <= 150 else None
    name, _space, commit = rest.partition(" @")
    if kind == "tag":
        return (kind, rest, "") if _TAG_RE.match(rest) and ".." not in rest else None
    if not _REF_RE.match(name) or ".." in name or "@{" in name or name.endswith(("/", ".", ".lock")):
        return None
    if commit and not _COMMIT_RE.match(commit):
        return None
    return kind, name, commit


class Entry(object):
    """One thing the project agreed on: the rule, why, who, when, where it applies, until when."""

    def __init__(self, **fields: object) -> None:
        self.id = ""
        self.status = "active"
        self.rule = ""
        self.why = ""
        self.who = ""
        self.when = ""
        self.paths = []  # type: List[str]
        self.commands = []  # type: List[str]
        self.tasks = []  # type: List[str]
        self.until = ""
        self.until_check = ""
        self.paths_to_come = []  # type: List[str]
        self.breaks_commands = []  # type: List[str]
        self.breaks_paths = []  # type: List[str]
        self.instead = ""
        self.block = ""
        self.block_since = ""
        self.block_why = ""
        self.broken = ""
        self.broken_last = ""
        self.source = ""
        self.supersedes = ""
        self.superseded_by = ""
        self.updated = ""
        self.ended = ""
        self.ended_why = ""
        self.applies = ""  # what a file's `applies:` line said, until load() has checked it; saving writes it from the lists
        self.extra = []  # type: List[Tuple[str, str]]  # lines with keys this version does not know
        self.body = ""
        self.problems = []  # type: List[str]  # filled by Store.load()
        for name, value in fields.items():
            if not hasattr(self, name):
                raise TypeError("an entry has no field '%s'" % name)
            setattr(self, name, value)

    @property
    def scoped(self) -> bool:
        return bool(self.paths or self.commands or self.tasks)

    @property
    def guarded(self) -> bool:
        """Whether the entry names an action that breaks it."""
        return bool(self.breaks_commands or self.breaks_paths)

    @property
    def blocked(self) -> bool:
        """Whether the plugin denies those actions."""
        return self.block == "on" and self.guarded

    @property
    def times_broken(self) -> int:
        return int(self.broken) if self.broken.isdigit() else 0

    def breaks_text(self) -> str:
        """The actions that break the entry, in words: 'running `npm install*`; changing `generated/**`'."""
        parts = []
        if self.breaks_commands:
            parts.append("running " + ", ".join("`%s`" % item for item in self.breaks_commands))
        if self.breaks_paths:
            parts.append("changing " + ", ".join("`%s`" % item for item in self.breaks_paths))
        return "; ".join(parts)

    def scope_text(self) -> str:
        """Where the entry applies, in words: 'everywhere' or 'paths: a, b; commands: c'."""
        parts = ["%s: %s" % (name, ", ".join(getattr(self, name))) for name in LIST_FIELDS if getattr(self, name)]
        return "; ".join(parts) or "everywhere"

    def texts(self) -> List[str]:
        """Every piece of text the entry holds, for the secret scan."""
        found = [self.id, self.status, self.when, self.supersedes, self.superseded_by, self.updated, self.ended]
        found += [self.block, self.block_since, self.broken, self.broken_last]
        found += [getattr(self, name) for name in TEXT_FIELDS]
        for name in LIST_FIELDS + MORE_LISTS:
            found += getattr(self, name)
        found += [value for _key, value in self.extra]
        found.append(self.body)
        return [text for text in found if text]


def _decode(raw: str) -> object:
    raw = raw.strip()
    if raw[:1] in ('"', "["):
        try:
            return json.loads(raw)
        except ValueError:
            pass
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1]
    return raw


def _as_text(value: object) -> str:
    if isinstance(value, list):
        return clean(", ".join(str(item) for item in value))
    return clean(value)


def _as_list(value: object) -> List[str]:
    if isinstance(value, str):
        text = value.strip()
        if text.startswith("[") and text.endswith("]"):
            text = text[1:-1]
        value = [item.strip().strip("'\"") for item in text.split(",")]
    if not isinstance(value, list):
        value = [value]
    return [clean(item) for item in value if clean(item)]


def parse_entry(text: str) -> Tuple[Optional[Entry], List[str]]:
    """Read an entry file. Returns (entry, problems); the entry is None when the file is not one."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[0].strip() != "---":
        return None, ["does not start with a '---' line"]
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        return None, ["its '---' block is not closed"]
    entry = Entry()
    problems = []  # type: List[str]
    seen = set()
    for number, line in enumerate(lines[1:end], 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _LINE_RE.match(line)
        if not match:
            problems.append("line %d is not 'key: value'" % number)
            continue
        key, raw = match.group(1), match.group(2)
        if key in seen:
            problems.append("'%s' is there twice" % key)
            continue
        seen.add(key)
        if key in LIST_FIELDS or key in MORE_LISTS:
            setattr(entry, key, _as_list(_decode(raw)))
        elif key in TEXT_FIELDS or key in PLAIN_FIELDS:
            setattr(entry, key, _as_text(_decode(raw)))
        else:
            entry.extra.append((key, raw.strip()))
    entry.body = "\n".join(lines[end + 1:]).strip("\n")
    return entry, problems


def validate(entry: Entry) -> List[str]:
    """What is wrong with an entry, as a list of short sentences. Empty when it is fine."""
    problems = []
    if not ID_RE.match(entry.id):
        problems.append("the id must be lower-case letters, digits and dashes, at most 63 characters")
    if entry.status not in STATUSES:
        problems.append("status must be one of: " + ", ".join(STATUSES))
    for name in ("rule", "why", "who"):
        if not getattr(entry, name):
            problems.append("'%s' is empty" % name)
    if not is_date(entry.when):
        problems.append("'when' must be a date like 2026-12-06")
    for name in ("updated", "ended", "block_since", "broken_last"):
        if getattr(entry, name) and not is_date(getattr(entry, name)):
            problems.append("'%s' must be a date like 2026-12-06" % name)
    for name in TEXT_FIELDS:
        length = len(getattr(entry, name))
        if length > LIMITS[name]:
            problems.append("'%s' is %d characters; keep it to %d" % (name, length, LIMITS[name]))
    if entry.until_check and parse_check(entry.until_check) is None:
        problems.append("'until_check' must be 'branch NAME', 'tag NAME', 'path PATH' or 'gone PATH'")
    for name in LIST_FIELDS + MORE_LISTS:
        items = getattr(entry, name)
        if len(items) > MAX_ITEMS:
            problems.append("'%s' has %d items; keep it to %d" % (name, len(items), MAX_ITEMS))
        if any(len(item) > MAX_ITEM_LENGTH for item in items):
            problems.append("an item in '%s' is longer than %d characters" % (name, MAX_ITEM_LENGTH))
    if entry.block not in BLOCKS:
        problems.append("'block' must be 'on' or 'off'")
    elif entry.block == "on" and not entry.guarded:
        problems.append("'block' is on, but no action is named in breaks_commands or breaks_paths")
    if entry.broken and not (entry.broken.isdigit() and len(entry.broken) <= 6):
        problems.append("'broken' must be a number")
    if entry.applies and entry.applies not in ("everywhere", "scoped"):
        problems.append("'applies' must be 'everywhere' or 'scoped'")
    elif entry.applies == "everywhere" and entry.scoped:
        problems.append("'applies' says everywhere, but paths, commands or tasks are listed")
    elif entry.applies == "scoped" and not entry.scoped:
        problems.append("'applies' says scoped, but no paths, commands or tasks are listed")
    return problems


def _quoted(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def format_entry(entry: Entry) -> str:
    """The text of an entry file."""
    lines = [
        "---",
        "id: " + entry.id,
        "status: " + entry.status,
        "rule: " + _quoted(entry.rule),
        "why: " + _quoted(entry.why),
        "who: " + _quoted(entry.who),
        "when: " + entry.when,
        "applies: " + ("scoped" if entry.scoped else "everywhere"),
    ]
    for name in LIST_FIELDS + MORE_LISTS:
        if getattr(entry, name):
            lines.append("%s: %s" % (name, json.dumps(getattr(entry, name), ensure_ascii=False)))
    lines.append("until: " + _quoted(entry.until))
    if entry.until_check:
        lines.append("until_check: " + _quoted(entry.until_check))
    lines.append("source: " + _quoted(entry.source))
    if entry.instead:
        lines.append("instead: " + _quoted(entry.instead))
    for name in ("block", "block_since"):
        if getattr(entry, name):
            lines.append("%s: %s" % (name, getattr(entry, name)))
    if entry.block_why:
        lines.append("block_why: " + _quoted(entry.block_why))
    for name in ("broken", "broken_last", "supersedes", "superseded_by", "updated", "ended"):
        if getattr(entry, name):
            lines.append("%s: %s" % (name, getattr(entry, name)))
    if entry.ended_why:
        lines.append("ended_why: " + _quoted(entry.ended_why))
    lines += ["%s: %s" % pair for pair in entry.extra]
    lines.append("---")
    text = "\n".join(lines) + "\n"
    if entry.body.strip():
        text += "\n" + entry.body.strip("\n") + "\n"
    return text


class Store(object):
    """The entries of one project."""

    def __init__(self, root: str) -> None:
        self.root = root
        self.dir = os.path.join(root, STORE_DIR, ENTRIES_DIR)

    def path(self, entry_id: str) -> str:
        return os.path.join(self.dir, entry_id + ".md")

    def relative_path(self, entry_id: str) -> str:
        return "/".join((STORE_DIR, ENTRIES_DIR, entry_id + ".md"))

    def load(self) -> Tuple[List[Entry], List[Tuple[str, str]]]:
        """Every entry that can be read, oldest first, and (file name, problem) for the rest."""
        entries = []  # type: List[Entry]
        unreadable = []  # type: List[Tuple[str, str]]
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            return entries, unreadable
        for name in names:
            if not name.endswith(".md") or name.startswith((".", "_")) or name.lower() == "readme.md":
                continue
            path = os.path.join(self.dir, name)
            try:
                if os.path.getsize(path) > MAX_FILE_BYTES:
                    unreadable.append((name, "is too large to be an entry"))
                    continue
                with open(path, encoding="utf-8") as handle:
                    text = handle.read()
            except (OSError, UnicodeDecodeError):
                unreadable.append((name, "cannot be read"))
                continue
            entry, problems = parse_entry(text)
            if entry is None:
                unreadable.append((name, problems[0]))
                continue
            if not entry.rule:
                unreadable.append((name, "has no rule"))
                continue
            stem = name[:-3]
            if entry.id and entry.id != stem:
                problems.append("its id line says '%s'" % entry.id)
            entry.id = stem  # the file name is the id
            entry.problems = problems + validate(entry)
            entry.applies = ""  # checked against the lists just now; from here on the lists decide
            entries.append(entry)
        entries.sort(key=lambda item: (item.when, item.id))
        return entries, unreadable

    def get(self, entry_id: str) -> Optional[Entry]:
        for entry in self.load()[0]:
            if entry.id == entry_id:
                return entry
        return None

    def free_id(self, wanted: str) -> str:
        """`wanted`, or `wanted-2`, `wanted-3`... when a file with that name is already there."""
        candidate, number = wanted, 1
        while os.path.exists(self.path(candidate)):
            number += 1
            suffix = "-%d" % number
            candidate = wanted[: 63 - len(suffix)].rstrip("-") + suffix
        return candidate

    def save(self, entry: Entry) -> str:
        """Write the entry file in one step, so a reader never sees half a file. Returns its path."""
        problems = validate(entry)
        if problems:
            raise ValueError("; ".join(problems))
        os.makedirs(self.dir, exist_ok=True)
        text = format_entry(entry)
        handle, temporary = tempfile.mkstemp(dir=self.dir, prefix=".writing-", suffix=".md")
        try:
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(temporary, 0o666 & ~mask)
            os.replace(temporary, self.path(entry.id))
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        return self.path(entry.id)


def git_top(path: str) -> Optional[str]:
    """The nearest folder at or above `path` that holds a `.git`, or None."""
    current = os.path.abspath(path)
    while True:
        if os.path.exists(os.path.join(current, ".git")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def find_root(base: str) -> str:
    """The project folder whose store to use, given the folder Claude was started in.

    It is that folder. Only when it sits inside a git repository and a folder above it, up to
    the repository's top, already has a store, that one is used, so sessions started in a
    subfolder share the repository's memory. A store is never looked for, or made, above the
    repository. hooks/run.sh follows the same rule in plain shell.
    """
    base = os.path.abspath(base)
    top = git_top(base)
    current = base
    while top is not None:
        if os.path.isdir(os.path.join(current, STORE_DIR, ENTRIES_DIR)):
            return current
        if current == top:
            break
        current = os.path.dirname(current)
    return base
