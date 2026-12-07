"""Where an entry applies: does this file, this command line or this message fall under it?

Plain matching, no guessing:

  paths     globs, read like .gitignore lines. `src/api/**` and `src/api` both mean that folder
            and everything below it, counted from the project's top. A pattern without a slash,
            like `*.sql` or `migrations`, matches that name at any depth.
  commands  the first words of a command: `npm test` matches `npm test --watch` and
            `cd web && npm test`, and does not match `pnpm test` or `npm run test`.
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


def commands_in(line: str, depth: int = 0) -> List[List[str]]:
    """Every simple command of a shell line, each as its list of words.

    A forgiving reading, made for matching and not for running: quotes are honoured, and
    `&&`, `||`, `;`, `|`, `&`, new lines, brackets, backticks and `$(` each start a new command.
    """
    commands = []  # type: List[List[str]]
    words = []  # type: List[str]
    word = None  # type: Optional[str]
    index, end = 0, len(line)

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
                    commands.extend(commands_in(found[place + 1], depth + 1))
                    break
        elif depth < 2 and name == "eval":
            commands.extend(commands_in(" ".join(found[1:]), depth + 1))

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
                words.append(word)
            word = None
            index += 1
        elif char in ";&|\n()`" or (char == "$" and line[index + 1:index + 2] == "("):
            if word is not None:
                words.append(word)
            word = None
            close_command()
            index += 2 if char == "$" else 1
        elif char == "#" and word is None:
            stop = line.find("\n", index)
            index = end if stop < 0 else stop
        else:
            word = (word or "") + char
            index += 1
    if word is not None:
        words.append(word)
    close_command()
    return commands


def command_matches(pattern: str, commands: Sequence[Sequence[str]]) -> bool:
    """Whether one of `commands` starts with the words of `pattern`. A `*` in the pattern is a wildcard."""
    wanted = (commands_in(pattern) or [pattern.split()])[0]
    if not wanted:
        return False
    for words in commands:
        if len(words) < len(wanted):
            continue
        first = words[0] if "/" in wanted[0] else os.path.basename(words[0])
        if fnmatch.fnmatchcase(first, wanted[0]) and all(fnmatch.fnmatchcase(words[place], wanted[place]) for place in range(1, len(wanted))):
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
