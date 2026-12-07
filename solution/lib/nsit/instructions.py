"""The project's own instruction files, read next to the memory so that the two stay in step.

A project's instructions are in two places: the entries of this memory, and the files Claude Code
loads by itself: CLAUDE.md at the top, .claude/CLAUDE.md, CLAUDE.local.md, and CLAUDE.md files in
subfolders. After a session they must not say two different things, or the same thing twice.

This module only reads. It finds, by their words, the lines of those files that are on the same
subject as a rule, lines that are there twice, and files that have outgrown their budget. Whether
a line says the same as an entry or contradicts it cannot be told from words, and is left to
Claude: `nsit` and the session-start index show the lines with file and line number, and Claude
makes the edit with its normal Edit tool. Nothing in the plugin ever writes to these files.
"""
import os
import re
import time
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

from . import dedupe
from .store import STORE_DIR, Entry

TOP = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
NESTED = "CLAUDE.md"
BUDGET_LINES = 200  # "The 200-Line Budget" of the guide on writing CLAUDE.md: every line must earn its place
MOST_FILES = 12
MOST_BYTES = 200 * 1024
MOST_LINES = 1500  # of all files together
WALK_DEPTH = 3
WALK_NAMES = 4000
WALK_SECONDS = 0.3
SKIP = frozenset(".git node_modules .venv venv __pycache__ .tox .mypy_cache .pytest_cache .next .nuxt .cache .idea .vscode dist build target vendor".split())
SHOWN = 70  # characters of a line that are quoted

# Words that most instruction lines of any project share: they count for half.
COMMON = frozenset(
    dedupe._stem(word)
    for word in """
    file files code change changes edit run test tests make project folder add new rule main branch build install commit
    config src lib app dir path name line work need want get set put keep let see find look fix update delete remove
    create write read check start stop open close move call show tell ask give take way thing time part case kind like
    good right wrong command commands script scripts repo repository version versions first before after every all
    """.split()
)
# Tools and choices that stand in for one another. A line about one and a rule about another are on
# the same subject ("Use npm for all installs." and "Install with pnpm."), though they share no name.
KINDS = (
    "npm npx pnpm yarn bun",
    "pip pip3 poetry uv pipenv pdm conda virtualenv venv",
    "jest vitest mocha jasmine pytest unittest tox nox rspec minitest",
    "eslint prettier biome ruff black flake8 pylint isort rubocop gofmt golangci clippy rustfmt",
    "make just task gradle gradlew maven mvn mvnw bazel nx turbo",
    "postgres postgresql mysql mariadb sqlite mongodb mongo redis",
    "squash rebase fast-forward",
    "monday tuesday wednesday thursday friday saturday sunday",
    "tabs spaces",
    "docker podman compose kubernetes kubectl helm",
)
_KIND_OF = {}  # type: Dict[str, str]
for _number, _names in enumerate(KINDS):
    for _name in _names.split():
        _KIND_OF[dedupe._stem(_name)] = "kind%d" % _number


def subject_words(text: str) -> FrozenSet[str]:
    """The words of a text, and for each tool among them a word for its kind."""
    found = dedupe.tokens(text)
    return found | frozenset(_KIND_OF[word] for word in found if word in _KIND_OF)


_NEGATION = re.compile(r"(?i)(?<![A-Za-z])(?:never|not|no|don['’]?t|do\s+not|without|avoid|stop|forbidden|cannot|can['’]?t|won['’]?t|must\s+not|instead\s+of)(?![A-Za-z])")


def said_no_to(text: str) -> FrozenSet[str]:
    """What a text says no to: the first telling word after each "never", "not", "no" and the like.

    "Never push to main; open a pull request" says no to pushing, "Always push to main; never open
    a pull request" to opening: the same words, and the opposite rule.
    """
    found = set()
    for match in _NEGATION.finditer(text):
        after = [word for word in dedupe.words(text[match.end():match.end() + 80]) if word not in dedupe.STOPWORDS]
        found.add(dedupe._stem(after[0]) if after else "")
    return frozenset(found)
_FENCE = re.compile(r"^\s*(?:```|~~~)")
_HEADING = re.compile(r"^\s{0,3}#{1,6}(?:\s|$)")
_MARKER = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+|>\s*)+(?:\[[ xX]\]\s+)?")
_NAME = re.compile(r"(?<=[a-z0-9,;)] )(?:[A-Z][A-Za-z0-9+#.-]*[A-Za-z0-9+#]|[A-Z]{2,})(?![A-Za-z])")
_ONLY_MARKUP = re.compile(r"^[\s|:*_=~<>/!-]*$|^\s*</?[A-Za-z][\w-]*>\s*$|^\s*\[[^\]]+\]:\s")


class Line(object):
    """One instruction line of a file: where it is, what it says, and its words."""

    def __init__(self, name: str, number: int, text: str) -> None:
        self.file = name
        self.number = number
        self.text = text.strip()
        bare = _MARKER.sub("", self.text)
        said = re.sub(r"[`*_]+", " ", bare)
        self.words = subject_words(said)  # type: FrozenSet[str]
        self.plain = dedupe.normalized(said)
        self.negative = said_no_to(said)
        # What the line itself marks as a name: words in backticks, and words with a capital that do not start a sentence.
        # A whole command or a long path in backticks names many things at once and none in particular: those are left out.
        spans = [span for span in re.findall(r"`([^`]+)`", bare) if " " not in span.strip() and len(dedupe.words(span)) <= 2]
        named = " ".join(spans) + " " + " ".join(_NAME.findall(re.sub(r"`[^`]*`", " ", bare)))
        self.named = dedupe.tokens(named) if named.strip() else frozenset()  # type: FrozenSet[str]

    @property
    def place(self) -> str:
        return "%s:%d" % (self.file, self.number)

    def quoted(self, most: int = SHOWN) -> str:
        text = " ".join(self.text.split())
        return text if len(text) <= most else text[: most - 1].rstrip() + "…"


class Found(object):
    """A line of an instruction file that is on the subject of a rule, and how near it is."""

    def __init__(self, line: Line, near: str) -> None:
        self.line = line
        self.near = near  # "same": the same words; "alike": nearly; "related": on the same subject


class Files(object):
    """The instruction files of one project, read once."""

    def __init__(self, root: str, seconds: float = WALK_SECONDS) -> None:
        self.root = root
        self.sizes = []  # type: List[Tuple[str, int]]  # (file, how many lines it has)
        self.lines = []  # type: List[Line]
        names = [name for name in TOP if os.path.isfile(os.path.join(root, *name.split("/")))]
        names += [name for name in _nested(root, seconds) if name not in names]
        for name in names[:MOST_FILES]:
            text = _read(os.path.join(root, *name.split("/")))
            if text is None:
                continue
            raw = text.split("\n")
            self.sizes.append((name, len(raw) - (1 if raw and raw[-1] == "" else 0)))
            self.lines += instruction_lines(name, raw)
            if len(self.lines) >= MOST_LINES:
                self.lines = self.lines[:MOST_LINES]
                break
        counts = {}  # type: Dict[str, int]
        for line in self.lines:
            for word in line.words:
                counts[word] = counts.get(word, 0) + 1
        often = max(4, len(self.lines) // 5)
        self.frequent = frozenset(word for word, count in counts.items() if count >= often)
        # A word that only one or two lines have, and that is no everyday word, tells what those lines are about
        # when the line itself marks it as a name (`unwrap()`, `billing/`, Playwright).
        self.rare = frozenset(
            word for word, count in counts.items() if count <= 2 and len(word) >= 3 and word not in COMMON and not word.startswith("kind") and not word.isdigit()
        )

    def __bool__(self) -> bool:
        return bool(self.sizes)

    __nonzero__ = __bool__

    def weight(self, words) -> float:
        return sum(0.5 if word in COMMON or word in self.frequent else 1.0 for word in words)

    def near(self, words: FrozenSet[str], negative: FrozenSet[str], line: Line) -> str:
        """How near a line is to a rule with these words: "same", "alike", "related", or "" for another subject."""
        shared = words & line.words
        if not shared:
            return ""
        common = self.weight(shared)
        smaller = min(self.weight(words), self.weight(line.words))
        both = self.weight(words | line.words)
        jaccard = common / both if both else 0.0
        contained = common / smaller if smaller else 0.0
        if jaccard >= 0.8 and negative == line.negative:
            return "same"
        if jaccard >= 0.5 or (min(len(words), len(line.words)) >= 3 and contained >= 0.75):
            return "alike"
        if common >= 1.5 and len(shared) >= 2 and (jaccard >= 0.25 or contained >= 0.5):
            return "related"
        telling = [word for word in shared if word not in COMMON and word not in self.frequent and not word.startswith("kind")]
        if len(telling) >= 2 or (len(shared) >= 3 and common >= 2.0 and contained >= 0.4):
            return "related"
        if shared & self.rare & line.named:  # one name that this line has and hardly another: "unwrap", "Playwright", "billing"
            return "related"
        return ""

    def on_subject(self, text: str, more: Sequence[str] = ()) -> List[Found]:
        """The lines on the subject of a rule (`more`: what else belongs to it, like its commands), nearest first."""
        words = subject_words(text)
        for extra in more:
            if extra.strip():
                words = words | subject_words(extra)
        negative = said_no_to(text)
        found = []  # type: List[Found]
        for line in self.lines:
            near = "same" if line.plain == dedupe.normalized(text) else self.near(words, negative, line)
            if near:
                found.append(Found(line, near))
        order = {"same": 0, "alike": 1, "related": 2}
        found.sort(key=lambda item: order[item.near])
        return found

    def twice(self, wide: bool = False) -> List[Tuple[Line, Line]]:
        """Pairs of lines that say the same thing in these files. With `wide`, also in other words (nearly the same ones)."""
        near = ("same", "alike") if wide else ("same",)
        pairs = []  # type: List[Tuple[Line, Line]]
        taken = set()
        for first in range(len(self.lines)):
            one = self.lines[first]
            if first in taken or len(one.words) < 3:
                continue
            for second in range(first + 1, len(self.lines)):
                other = self.lines[second]
                if second in taken or len(other.words) < 3 or one.negative != other.negative:
                    continue
                if one.plain == other.plain or self.near(one.words, one.negative, other) in near:
                    pairs.append((one, other))
                    taken.add(second)
        return pairs

    def over_budget(self) -> List[Tuple[str, int]]:
        return [(name, count) for name, count in self.sizes if count > BUDGET_LINES]


def _read(path: str) -> Optional[str]:
    try:
        if os.path.islink(path) or os.path.getsize(path) > MOST_BYTES:
            return None
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().replace("\r\n", "\n")
    except OSError:
        return None


def _nested(root: str, seconds: float) -> List[str]:
    """CLAUDE.md files in subfolders, looked for a few levels deep and for a moment only."""
    found = []  # type: List[str]
    deadline = time.monotonic() + seconds
    seen = 0
    for folder, folders, files in os.walk(root):
        inside = "" if folder == root else os.path.relpath(folder, root).replace(os.sep, "/")
        depth = inside.count("/") + 1 if inside else 0
        if inside and NESTED in files and inside != ".claude":
            found.append(inside + "/" + NESTED)
        seen += len(folders) + len(files)
        if seen > WALK_NAMES or time.monotonic() > deadline or len(found) >= MOST_FILES:
            break
        folders[:] = [] if depth >= WALK_DEPTH else sorted(name for name in folders if name not in SKIP and name != STORE_DIR and not name.startswith("."))
    return sorted(found)


def instruction_lines(name: str, raw: Sequence[str]) -> List[Line]:
    """The lines of a file that instruct: no headings, no code blocks, no comments, no bare markup."""
    found = []  # type: List[Line]
    fenced = commented = False
    for number, text in enumerate(raw, 1):
        if _FENCE.match(text):
            fenced = not fenced
            continue
        if fenced:
            continue
        if commented:
            commented = "-->" not in text
            continue
        if text.lstrip().startswith("<!--"):
            commented = "-->" not in text
            continue
        if not text.strip() or _HEADING.match(text) or _ONLY_MARKUP.match(text):
            continue
        line = Line(name, number, text)
        if len(line.words) >= 2:
            found.append(line)
    return found


def words_of(entry: Entry) -> List[str]:
    """What belongs to an entry's subject besides its rule: what to do instead, its commands, what breaks it."""
    return [entry.instead] + list(entry.commands) + [pattern.replace("*", " ") for pattern in entry.breaks_commands]


def for_entry(files: Files, entry: Entry) -> List[Found]:
    return files.on_subject(entry.rule, words_of(entry)) if files else []
