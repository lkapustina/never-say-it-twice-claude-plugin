"""Lets the plugin's own nsit command run without a permission prompt.

Claude Code runs the PreToolUse hook (pre_tool_use.py) before every Bash call and hands it the
command line. The answer here is "allow" only when that line is exactly one nsit command and
nothing else: no second command, no pipe, no file redirection, and nothing in it that the shell
would expand or run. Every other call gets no "allow", and Claude Code decides about it as it
always does.

"allow" only skips the prompt. The person's own deny and ask rules still apply, and in plan
mode Claude Code ignores it for a command that writes.
"""
import os
import re
from typing import Dict, List, Optional, Tuple

from . import scope

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUR_NSIT = os.path.join(PLUGIN_ROOT, "bin", "nsit")

REASON = "one nsit command of the never-say-it-twice plugin: it only reads and writes the project's memory"
ALONE = (
    "nsit runs without a permission prompt only as one command on its own. Run it again as a single "
    "`nsit ...` call: nothing chained or piped (`&&`, `||`, `;`, `|`), no file redirection, no `$VARIABLE`, "
    "`$(...)` or backticks, and every value in single quotes."
)
SHADOWED = "Another program called nsit comes first on the PATH here. Run the plugin's own by its full path: \"%s\""

# The only characters a word may hold outside quotes. Everything else there could make the shell
# do more than pass the word on: ; & | < > ( ) end or join commands, $ and ` expand or run
# something, * ? [ ] { } ~ turn into other words, # starts a comment.
_PLAIN = frozenset("-_./,:=@%+")


def one_command(line: str) -> Optional[List[str]]:
    """The words of `line` when it is one simple command, split as a POSIX shell splits it.

    None when the shell would do anything more than start one program with exactly these
    words: run a second command, redirect to a file, or expand a variable, a command or a
    file-name pattern.
    """
    words = []  # type: List[str]
    word = None  # type: Optional[str]
    line = line.strip(" \t\n")
    index, end = 0, len(line)
    while index < end:
        char = line[index]
        if char == "'":  # literal up to the next '
            close = line.find("'", index + 1)
            if close < 0:
                return None
            word = (word or "") + line[index + 1:close]
            index = close + 1
        elif char == '"':  # literal up to the next ", except that $ and ` would still expand
            word = word or ""
            index += 1
            while True:
                if index >= end:
                    return None
                char = line[index]
                if char == '"':
                    index += 1
                    break
                if char in "$`":
                    return None
                if char == "\\" and line[index + 1:index + 2] in ("$", "`", '"', "\\", "\n"):
                    if line[index + 1] != "\n":
                        word += line[index + 1]
                    index += 2
                else:
                    word += char
                    index += 1
        elif char == "\\":  # the next character is literal; a backslash at a line's end joins the lines
            if index + 1 >= end:
                return None
            if line[index + 1] != "\n":
                word = (word or "") + line[index + 1]
            index += 2
        elif char in " \t":
            if word is not None:
                words.append(word)
                word = None
            index += 1
        elif word is None and words and line[index:] == "2>&1":
            break  # a closing 2>&1 only joins the command's two outputs; no file is written
        elif char.isalnum() or char in _PLAIN:
            if char == "=" and word is None:
                return None  # zsh reads a word that starts with = as a program to look up
            word = (word or "") + char
            index += 1
        else:
            return None
    if word is not None:
        words.append(word)
    return words


def _same_file(one: str, other: str) -> bool:
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def _first_on_path(name: str, path: str, cwd: str) -> Optional[str]:
    """The program a shell in `cwd` would start for `name`, as far as this process can see."""
    for folder in path.split(os.pathsep):
        candidate = os.path.join(cwd, folder, name)  # an empty or relative folder counts from cwd
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _tries_nsit(line: str, ours: str) -> bool:
    """Whether a line that is more than one plain command has nsit as one of its commands."""
    return re.search(r"(?:^|[;&|(\n])\s*(?:nsit|[\"']?%s[\"']?)(?=\s|$)" % re.escape(ours), line.strip()) is not None


def nsit_commands(line: str, ours: str = OUR_NSIT) -> List[List[str]]:
    """Every nsit command of a shell line, each as its words: also one behind `&&`, in `sh -c '...'` or after `env`."""
    return [words for words in scope.commands_in(line) if os.path.basename(words[0]) == "nsit" or _same_file(words[0], ours)]


def action_of(words: List[str]) -> Tuple[str, str, Optional[str]]:
    """What an nsit command does: (action, entry id, the folder --root names or None)."""
    root = None  # type: Optional[str]
    plain = []  # type: List[str]
    place = 1
    while place < len(words) and len(plain) < 2:
        word = words[place]
        if word == "--root" and not plain:
            root = words[place + 1] if place + 1 < len(words) else ""
            place += 2
            continue
        if word.startswith("--root=") and not plain:
            root = word[len("--root="):]
        elif not word.startswith("-"):
            plain.append(word)
        elif plain:
            break  # the options of the action: the id stands before them
        place += 1
    return (plain[0] if plain else ""), (plain[1] if len(plain) > 1 else ""), root


def decide(command: str, cwd: str, env: Dict[str, str], ours: str = OUR_NSIT) -> Optional[Dict[str, str]]:
    """The answer for one Bash call: "allow", a note for Claude, or None to say nothing."""
    words = one_command(command)
    if words is None:
        return {"additionalContext": ALONE} if _tries_nsit(command, ours) else None
    if not words:
        return None
    if words[0] == "nsit":
        # Claude Code puts the plugin's bin/ on the Bash tool's PATH. If the PATH this hook sees
        # has another nsit first, for example one inside the project, the bare name would start
        # that one: never wave it through.
        first = _first_on_path("nsit", env.get("PATH", ""), cwd)
        if first is not None and not _same_file(first, ours):
            return {"additionalContext": SHADOWED % ours}
    elif not (os.path.isabs(words[0]) and _same_file(words[0], ours)):
        return None
    if any(word == "--root" or word.startswith("--root=") for word in words[1:]):
        return None  # --root points nsit at another folder: that is for the person to agree to
    return {"permissionDecision": "allow", "permissionDecisionReason": REASON}

