"""Where an entry applies: does this file, this command line or this message fall under it?

Plain matching, no guessing:

  paths     globs, read like .gitignore lines. `src/api/**` and `src/api` both mean that folder
            and everything below it, counted from the project's top. A pattern without a slash,
            like `*.sql` or `migrations`, matches that name at any depth.
  commands  the first words of a command: `npm test` matches `npm test --watch` and
            `cd web && npm test`, and does not match `pnpm test` or `npm run test`. A `*` inside
            a word is a wildcard (`npm install*`); a `*` on its own stands for any words, also
            none (`git push * main`).
  tasks     a word or a short phrase in the person's message: `release` matches "releases" and
            "releasing" too.
"""
import fnmatch
import os
import re
from typing import Dict, List, Optional, Pattern, Sequence, Tuple

_CACHE = {}  # type: Dict[str, Optional[Pattern]]


# --- paths ---------------------------------------------------------------------------------


def _segment(pattern: str) -> str:
    """One path segment of a glob as a regular expression. `*`, `?` and `[...]` never cross a slash."""
    out = ""
    index = 0
    while index < len(pattern):
        char = pattern[index]
        close = pattern.find("]", index + 2) if char == "[" else -1
        if char == "*":
            out += "[^/]*"
        elif char == "?":
            out += "[^/]"
        elif close > 0:
            body = pattern[index + 1:close]
            negate = body[:1] in ("!", "^")
            body = re.sub(r"([\\\[\]^])", r"\\\1", body[1:] if negate else body)
            out += "[%s%s]" % ("^/" if negate else "", body)
            index = close
        else:
            out += re.escape(char)
        index += 1
    return out


def path_parts(pattern: str) -> Tuple[str, bool, List[str]]:
    """A path glob as (its text, whether it is counted from the project's top, its segments)."""
    text = pattern.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    anchored = "/" in text.rstrip("/")  # as in .gitignore: a slash anywhere but the end ties it to the top
    parts = [part for part in text.split("/") if part not in ("", ".")]
    while parts and parts[-1] == "**":
        parts.pop()  # `a/**` is `a` and all below it, which every pattern means anyway
    return text, anchored, parts


def has_wildcard(text: str) -> bool:
    return re.search(r"[*?\[]", text) is not None


def path_regex(pattern: str) -> Optional[Pattern]:
    """A path glob as a regular expression over a path relative to the project's top, or None."""
    key = "path:" + pattern
    if key not in _CACHE:
        text, anchored, parts = path_parts(pattern)
        compiled = None  # type: Optional[Pattern]
        if parts:
            body = ""
            for part in parts:
                body += "(?:[^/]+/)*" if part == "**" else _segment(part) + "/"
            try:
                compiled = re.compile("^" + ("" if anchored else "(?:[^/]+/)*") + body[:-1] + "(?:/.*)?$")
            except re.error:
                compiled = None
        elif text.strip("/") or "**" in text:
            compiled = re.compile("^.*$")  # `**`: everything
        _CACHE[key] = compiled
    return _CACHE[key]


def path_matches(patterns: Sequence[str], relative_path: str) -> bool:
    for pattern in patterns:
        regex = path_regex(pattern)
        if regex is not None and regex.match(relative_path):
            return True
    return False


def relative(path: str, root: str, cwd: str = "") -> Optional[str]:
    """`path` as seen from the project's top, with forward slashes. None when it is not inside."""
    if path.startswith("~"):
        path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(cwd or root, path)
    for one, other in ((os.path.normpath(path), os.path.normpath(root)), (os.path.realpath(path), os.path.realpath(root))):
        try:
            found = os.path.relpath(one, other)
        except ValueError:  # another drive
            continue
        if found != "." and found != ".." and not found.startswith(".." + os.sep):
            return found.replace(os.sep, "/")
    return None


def static_prefix(glob: str) -> str:
    """The folders a search glob names before its first wildcard: `src/api/**/*.ts` gives `src/api`."""
    kept = []
    for part in glob.replace("\\", "/").split("/"):
        if re.search(r"[*?\[{]", part):
            break
        kept.append(part)
    else:
        return glob
    return "/".join(kept)


# --- commands ------------------------------------------------------------------------------

_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_KEYWORDS = frozenset("if then else elif fi do done while until for case esac ! { } time".split())
_WRAPPERS = frozenset("sudo doas env nohup command exec nice builtin".split())
_SHELLS = frozenset("sh bash zsh dash ksh".split())
_SHELL_C = re.compile(r"^-[a-z]*c$")


def _program(words: List[str]) -> List[str]:
    """A command without what stands before the program's name: `FOO=1 sudo -E npm test` gives `npm test`."""
    words = list(words)
    while words:
        first = words[0]
        if _ASSIGNMENT.match(first) or first in _KEYWORDS:
            words.pop(0)
        elif os.path.basename(first) in _WRAPPERS:
            words.pop(0)
            while words and (words[0].startswith("-") or _ASSIGNMENT.match(words[0])):
                words.pop(0)
        else:
            break
    return words


def _without_here_document(line: str, index: int) -> Tuple[str, int]:
    """At a `<<` in `line`: the line without the text that is fed to the command, and where to read on."""
    place = index + 2
    if line[place:place + 1] == "<":  # <<< 'text': one word, read as a word
        return line, place + 1
    if line[place:place + 1] == "-":
        place += 1
    match = re.match(r"[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1", line[place:])
    if not match:
        return line, place
    place += match.end()
    first = line.find("\n", place)
    if first < 0:
        return line, place
    rest = line[first + 1:].split("\n")
    for number, text in enumerate(rest):
        if text.strip() == match.group(2):
            return line[:first + 1] + "\n".join(rest[number + 1:]), place
    return line[:first], place  # never closed: all that follows is its text


def commands_in(line: str, depth: int = 0, written: Optional[List[Tuple[int, str]]] = None, first: int = 0) -> List[List[str]]:
    """Every simple command of a shell line, each as its list of words.

    A forgiving reading, made for matching and not for running: quotes are honoured, and
    `&&`, `||`, `;`, `|`, `&`, new lines, brackets, backticks and `$(` each start a new command.
    The text of a here-document is not read as commands. A word that output is redirected to
    (`> file`) is no word of the command: it is added to `written` when that list is given,
    together with the place of its command in the list that is returned.
    """
    commands = []  # type: List[List[str]]
    words = []  # type: List[str]
    word = None  # type: Optional[str]
    index, end = 0, len(line)
    target = [False]  # whether the word being read is where output is redirected to

    def close_word() -> None:
        if target[0]:
            if written is not None:
                written.append((first + len(commands), word or ""))
            target[0] = False
        else:
            words.append(word or "")

    def close_command() -> None:
        found = _program(words)
        del words[:]
        if not found:
            return
        commands.append(found)
        name = os.path.basename(found[0])
        if depth < 2 and name in _SHELLS:  # sh -c 'npm test'
            for place in range(1, len(found) - 1):
                if _SHELL_C.match(found[place]):
                    commands.extend(commands_in(found[place + 1], depth + 1, written, first + len(commands)))
                    break
        elif depth < 2 and name == "eval":
            commands.extend(commands_in(" ".join(found[1:]), depth + 1, written, first + len(commands)))

    while index < end:
        char = line[index]
        if char == "'":
            close = line.find("'", index + 1)
            close = end if close < 0 else close
            word = (word or "") + line[index + 1:close]
            index = close + 1
        elif char == '"':
            word = word or ""
            index += 1
            while index < end and line[index] != '"':
                if line[index] == "\\" and line[index + 1:index + 2] in ("$", "`", '"', "\\", "\n"):
                    word += "" if line[index + 1] == "\n" else line[index + 1]
                    index += 2
                else:
                    word += line[index]
                    index += 1
            index += 1
        elif char == "\\":
            if line[index + 1:index + 2] not in ("", "\n"):
                word = (word or "") + line[index + 1]
            index += 2
        elif char in " \t" or char in "<>":
            if word is not None and not (char in "<>" and word.isdigit()):  # the 2 of `2>` is no word
                close_word()
            word = None
            index += 1
            if char == "<" and line[index:index + 1] == "<":
                line, index = _without_here_document(line, index - 1)
                end = len(line)
            elif char == ">":
                join = re.match(r"&(?:\d+|-)", line[index:])  # 2>&1 joins two outputs: no file is written
                target[0] = join is None
                index += join.end() if join else 0
        elif char in ";&|\n()`" or (char == "$" and line[index + 1:index + 2] == "("):
            if word is not None:
                close_word()
            word = None
            if not (char == "|" and target[0]) and not (char == "&" and line[index + 1:index + 2] == ">"):  # `>|`, `&>`
                close_command()
            index += 2 if char == "$" else 1
        elif char == "#" and word is None:
            stop = line.find("\n", index)
            index = end if stop < 0 else stop
        else:
            word = (word or "") + char
            index += 1
    if word is not None:
        close_word()
    close_command()
    return commands


def _starts_with(wanted: Sequence[str], words: Sequence[str], at: int = 0, place: int = 0) -> bool:
    """Whether `words` from `place` on start with `wanted` from `at` on. A `*` on its own stands for any words, also none."""
    while at < len(wanted):
        if wanted[at] == "*":
            return any(_starts_with(wanted, words, at + 1, later) for later in range(place, len(words) + 1))
        if place >= len(words) or not fnmatch.fnmatchcase(words[place], wanted[at]):
            return False
        at, place = at + 1, place + 1
    return True


def command_matches(pattern: str, commands: Sequence[Sequence[str]]) -> bool:
    """Whether one of `commands` starts with the words of `pattern`. A `*` in the pattern is a wildcard."""
    wanted = pattern.split() if "*" in pattern.split() else (commands_in(pattern) or [pattern.split()])[0]
    if not wanted or wanted[0] == "*":
        return False
    for words in commands:
        if not words:
            continue
        first = words[0] if "/" in wanted[0] else os.path.basename(words[0])
        if fnmatch.fnmatchcase(first, wanted[0]) and _starts_with(wanted, words, 1, 1):
            return True
    return False


_TAKES_AWAY = frozenset("rm rmdir unlink shred mv".split())
_CHANGES = frozenset("truncate touch mkdir chmod chown chgrp tee patch".split())
_CHANGES_LAST = frozenset("cp install rsync ln scp".split())
_CHANGES_IN_PLACE = frozenset("sed gsed perl ruby".split())
_GIT_CHANGES = frozenset("rm mv checkout restore clean stash apply reset".split())


def changed_by(commands: Sequence[Sequence[str]], redirected: Sequence[Tuple[int, str]], cwd: str) -> List[Tuple[str, bool]]:
    """What a command line plainly writes, removes or moves, as paths (joined to the folder each command runs in).

    Each comes with whether all that lies below it goes too (rm, mv, git checkout of a folder).
    Plainly means: where output is redirected to, and the files that programs made for changing
    files are pointed at (rm, mv, cp, tee, touch, sed -i, git rm and the like). A `cd`, `pushd`
    or `popd` earlier in the line, and `git -C`, are followed. What a script or another program
    writes cannot be seen from the command line.
    """
    found = []  # type: List[Tuple[str, bool]]
    where, before, stack = cwd, cwd, []  # type: str, str, List[str]

    def at(base: str, word: str) -> str:
        return os.path.normpath(os.path.join(base, os.path.expanduser(word) if word.startswith("~") else word))

    for index, words in enumerate(commands):
        name = os.path.basename(words[0])
        named = [word for word in words[1:] if word and not word.startswith("-")]
        if name in ("cd", "pushd"):
            if name == "pushd":
                stack.append(where)
            if words[1:2] == ["-"]:
                where, before = before, where
            else:
                where, before = at(where, named[0] if named else "~"), where
            continue
        if name == "popd":
            where, before = (stack.pop() if stack else where), where
            continue
        base = where
        if name == "git":
            rest = list(words[1:])
            while len(rest) > 1 and rest[0] == "-C":  # git -C folder ...: as if started there
                base, rest = at(base, rest[1]), rest[2:]
            named = [word for word in rest if word and not word.startswith("-")]
        changed = []  # type: List[Tuple[str, bool]]
        if name in _TAKES_AWAY:
            changed = [(word, True) for word in named]
        elif name in _CHANGES:
            changed = [(word, False) for word in named]
        elif name in _CHANGES_LAST:
            into = [word.split("=", 1)[1] for word in words[1:] if word.startswith("--target-directory=")]
            into += [words[place + 1] for place in range(1, len(words) - 1) if words[place] == "-t"]
            changed = [(word, False) for word in into or named[-1:]]
        elif name in _CHANGES_IN_PLACE:
            if any(re.match(r"^-[A-Za-z]*i", word) or word.startswith("--in-place") for word in words[1:]):
                changed = [(word, False) for word in named if os.path.lexists(at(base, word))]  # not the script
        elif name == "dd":
            changed = [(word[3:], False) for word in words[1:] if word.startswith("of=")]
        elif name == "find":
            if any(word in ("-delete", "-exec", "-execdir", "-ok") for word in words[1:]):
                changed = [(word, True) for word in named[:1]]
        elif name == "git" and len(named) > 1 and named[0] in _GIT_CHANGES:
            changed = [(word, True) for word in named[1:]]
        found += [(at(base, word), below_too) for word, below_too in changed if word]
        found += [(at(where, word), False) for place, word in redirected if place == index and word]
    found += [(at(where, word), False) for place, word in redirected if place >= len(commands) and word]
    return found


def touches(patterns: Sequence[str], relative_path: str, below_too: bool = False) -> bool:
    """Whether changing `relative_path` changes files the patterns cover.

    With `below_too` (the path is removed or moved with all it holds), a folder above the
    covered files counts as well; "." is the project's own folder.
    """
    path = relative_path.strip("/")
    if not path or path == ".":
        return below_too and any(pattern.strip() for pattern in patterns)
    if path_matches(patterns, path):
        return True
    if below_too:
        for pattern in patterns:
            text, anchored, _parts = path_parts(pattern)
            if anchored and static_prefix(text).strip("/").startswith(path + "/"):
                return True
    return False


def path_words(commands: Sequence[Sequence[str]], root: str, cwd: str) -> List[str]:
    """The words of a command line that name something inside the project, as paths from its top."""
    found = []  # type: List[str]
    for words in commands:
        for word in words[1:]:
            if word.startswith("-"):
                if "=" not in word:
                    continue
                word = word.split("=", 1)[1]  # --config=src/app.yml
            if not word or len(word) > 400:
                continue
            full = os.path.expanduser(word) if word.startswith("~") else word
            if not os.path.isabs(full):
                full = os.path.join(cwd or root, full)
            if "/" in word or "." in word or os.path.lexists(full):
                inside = relative(full, root)
                if inside and inside not in found:
                    found.append(inside)
    return found


# --- tasks ---------------------------------------------------------------------------------


def task_regex(task: str) -> Optional[Pattern]:
    """A task word or phrase as a regular expression over a message, with its everyday endings."""
    key = "task:" + task
    if key not in _CACHE:
        parts = []
        for word in re.findall(r"[^\W_]+", task.lower()):
            forms = [re.escape(word) + r"(?:s|es|d|ed|ing)?"]
            if len(word) > 3 and word.endswith("e"):
                forms.append(re.escape(word[:-1]) + "ing")  # release, releasing
            if len(word) > 3 and word.endswith("y"):
                forms.append(re.escape(word[:-1]) + "ie[sd]")  # dependency, dependencies
            if len(word) > 2 and word[-1] not in "aeiouywsx" and word[-2] in "aeiou":
                forms.append(re.escape(word + word[-1]) + "(?:ing|ed)")  # ship, shipping
            parts.append("(?:%s)" % "|".join(forms))
        _CACHE[key] = re.compile(r"(?<![^\W_])" + r"[\W_]+".join(parts) + r"(?![^\W_])", re.I) if parts else None
    return _CACHE[key]


def task_matches(tasks: Sequence[str], message: str) -> bool:
    for task in tasks:
        regex = task_regex(task)
        if regex is not None and regex.search(message):
            return True
    return False
