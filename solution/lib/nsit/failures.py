"""After a command fails: is there something to learn about how the project works?

Claude Code runs the PostToolUseFailure hook when a Bash command ends with a non-zero exit code,
and hands it the command line and the output. Most failures are no lesson: a search that finds
nothing, a test that fails while the code is being fixed. Asking about each would be noise.
So a failure is put in one of four groups, by plain pattern matching on what the hook is given:

  an answer   the program is one whose exit code is an answer (grep, test, diff, ls, git diff ...):
              nothing is asked, now or later.
  the code    the output is the code's own report (failed tests, compiler, type and lint errors).
              Nothing is asked now. It is noted for the turn, and asked about at the end only if
              the same program worked again with no file edited in between: then it was not the
              code after all ("the test database is missing", and `make setup` put it there).
  a lesson    the output says the command itself does not fit this project: command not found,
              a missing script, an unknown option, a missing module, a lock file or a message that
              names another tool ("use pnpm"), a service that is not running, a setting that is
              missing. Claude is asked right away, once per program in a session, to record what
              works once it knows.
  unclear     everything else. Nothing is asked now. The failure is noted for the turn, and the
              Stop hook asks once at the end of the turn (stop.py) unless it was settled by then:
              something was recorded, or a file was edited and the program then worked (the code
              was fixed). A program that worked again with no file edited in between is not
              settled: another step made it work, and that step may be the lesson.

The question at the end of the turn is asked once, in one of two wordings. When a failure that
read like a lesson is still not settled and another command worked after it, the question is
firm: the working way was found, so it is to be recorded now unless the memory has it. In every
other case it is the soft one: record it if there is something to record.

What is kept about a failure, in the session's files, is a hash of the program's name and
first words ("npm test") and, when it is a plain word, the program's name. Never the command
line and never its output: both can hold secrets.
"""
import hashlib
import os
import re
from typing import List, Optional, Sequence, Tuple

from . import scope

# Programs whose exit code is an answer, or that only move about and print: their failing teaches nothing about the project.
ANSWERS = frozenset(
    """
    grep egrep fgrep rg ag ack test [ [[ diff cmp comm which whereis type command hash ls stat find cat head tail wc file
    pgrep pidof ps lsof ss true false exit return kill pkill killall sleep wait read echo printf cd pushd popd export set
    unset source . : mkdir rm rmdir mv cp touch ln chmod chown tee date env pwd id whoami uname df du readlink realpath
    basename dirname seq sort uniq cut tr awk sed xargs jq yq nc ping curl wget dig host nslookup timeout time nsit
    """.split()
)
GIT_ANSWERS = frozenset(
    "diff grep status log show ls-files rev-parse show-ref merge-base cat-file branch tag check-ignore ls-remote config describe blame remote reflog shortlog".split()
)
# Tools that do the same job: when the output of one names another, the project most likely uses the other.
FAMILIES = (
    frozenset("npm npx pnpm yarn bun".split()),
    frozenset("pip pip3 poetry uv pipenv pdm conda".split()),
    frozenset("python python3 py".split()),
    frozenset("make just task".split()),
    frozenset("mvn mvnw gradle gradlew".split()),
    frozenset("jest vitest mocha".split()),
    frozenset("pytest tox nox".split()),
    frozenset("docker docker-compose podman".split()),
)

_PLAIN_WORD = re.compile(r"^[a-z][a-z0-9:_-]{0,30}$")
_PLAIN_NAME = re.compile(r"^[a-z][a-z-]{0,23}[0-9]{0,2}$")
_LESSON = re.compile(
    r"""(?imx)
        command\s+not\s+found | :\s+not\s+found\s*$ | is\s+not\s+recognized\s+as | no\s+such\s+(?:command|subcommand|task|target|recipe|script)
      | unknown\s+(?:command|subcommand|option|flag|argument|script|target|task) | unrecogni[sz]ed\s+(?:option|argument|arguments|command|subcommand)
      | invalid\s+(?:option|choice|command|subcommand) | illegal\s+option | missing\s+script | no\s+script\s+named | script\s+not\s+found
      | ^\s*usage:\s | did\s+you\s+mean | no\s+rule\s+to\s+make\s+target | no\s+targets?\s+specified | permission\s+denied | operation\s+not\s+permitted
      | not\s+a\s+git\s+repository | no\s+module\s+named | modulenotfounderror | cannot\s+find\s+(?:module|package) | err_module_not_found | module\s+not\s+found
      | could\s+not\s+find\s+(?:a\s+|an\s+|the\s+)?(?:module|package|gem|crate|project|task|config|configuration|makefile|package\.json|pyproject|cargo\.toml|go\.mod)
      | (?:is|are)\s+not\s+installed | please\s+install | needs?\s+to\s+be\s+installed | unsupported\s+engine | ebadengine | wrong\s+(?:node|python|ruby|java)\s+version
      | requires?\s+(?:node|python|ruby|java|go|rust|php|npm|pnpm|yarn)\b
      | \b(?:use|uses|using|run|try|with)\s+["'`]?(?:pnpm|yarn|bun|npm|npx|poetry|uv|pipenv|pdm|hatch|make|just|cargo|gradle|gradlew|mvn|mvnw|docker\s+compose|nx|turbo|tox|nox)\b
      | err_pnpm | eusage | lock\s?file | packagemanager | only-allow | unsupported\s+url\s+type
      | econnrefused | connection\s+refused | could\s+not\s+connect | cannot\s+connect | daemon\s+(?:is\s+)?not\s+running
      | (?:environment|env)\s+variable\b.{0,80}\b(?:not\s+set|missing|required|undefined|unset) | missing\s+(?:required\s+)?(?:environment|env)\b | must\s+be\s+set
      | no\s+(?:configuration|config)\s+(?:file\s+)?found | config(?:uration)?\s+file\b.{0,60}\bnot\s+found
      | must\s+be\s+run\s+(?:from|in|as|inside|with) | \brun\s+.{1,40}\s+first\b | have\s+you\s+run | has\s+been\s+(?:removed|renamed|replaced)
      | \buse\b.{0,60}\binstead\b | \binstead,?\s+(?:use|run|try)\b
    """
)
# The code's own report. Read with capitals as written: "FAILED" is a test runner's word, "failed" is anybody's.
_CODE = re.compile(
    r"""(?mx)
        \b\d+\s+(?:failed|failing|failures?|errors?|problems?)\b | \bFAILED\b | \bFAIL\b | ^---\s+FAIL | \bAssertionError\b | \b[Aa]ssertion\s+failed
      | \b[Ee]xpected\b.{0,120}\b(?:[Rr]eceived|but\s+(?:got|was)|to\s+(?:be|equal|have|match|contain)|[Aa]ctual)\b | \berror\s+TS\d+ | \berror\[E\d+\]
      | \b(?:SyntaxError|TypeError|ReferenceError|NameError|ValueError|KeyError|AttributeError|IndexError|ZeroDivisionError|RuntimeError|NullPointerException)\b
      | ^\S+:\d+:\d+:\s+(?:error|warning)\b | ^\S+\.\w+:\d+:\s+error\b | ^\S+\.\w+\(\d+,\d+\):\s+error\b | \bpanic:\s | \bTraceback\s+\(most\s+recent
      | \b[Cc]ompilation\s+(?:failed|error) | \bcannot\s+find\s+symbol\b | ✖\s+\d+\s+problems?
    """
)
MOST_TEXT = 20000

HOW_TO_WORD = (
    "Word the rule as the working way from the start, so that following it avoids the failure, not as a reaction to "
    "it. Right: \"Run make setup before make test.\" Wrong: \"If make test fails, run make setup.\" When more than one "
    "thing failed on the way, the rule is the whole working way from the start."
)
ASK = (
    "Project memory (never-say-it-twice): this command failed in a way that may say how this project really works "
    "(the wrong tool, a missing step, the wrong folder, a setting). Once you know what works, record it, so that the "
    "next session does not start with the same failure: `nsit add --source failure --command '<the first words of the "
    "command that failed>' --rule '<what to do from the start>' --why '<why it fails without that>'`. " + HOW_TO_WORD + " "
    "If the code was at fault, or it was a one-off, record nothing."
)
ASK_AT_THE_END = (
    "Asked once by the never-say-it-twice plugin, before this turn ends: %s failed in this turn, and nothing was recorded "
    "in the project memory since. (A command that worked later counts too when no file was edited in between: then "
    "another step made it work.) If the failure showed how this project really works (the wrong tool, a missing step, "
    "the wrong folder, a setting) and you know what works, record it now with the `never-say-it-twice:remember` "
    "skill: `nsit add --source failure --command '<the first words of the command that failed>' --rule '<what to do "
    "from the start>' --why '<why it fails without that>'`. " + HOW_TO_WORD + " If there is nothing to record (the code "
    "was at fault, a one-off, or the memory already has it), that is a fine answer: record nothing. Either way, end "
    "the turn by giving the person your answer once more as you gave it, with one line added only if you recorded "
    "something; do not mention this question. You will not be asked again."
)


ASK_FIRMLY = (
    "Asked once by the never-say-it-twice plugin, before this turn ends: %s failed in this turn in a way that looked "
    "like the wrong tool or a missing step for this project%s, another command worked afterwards, and nothing was "
    "recorded in the project memory since. So the working way was found in this turn: record it now, unless an entry "
    "in the memory already says it, with the `never-say-it-twice:remember` skill: `nsit add --source failure "
    "--command '<the first words of the command that failed>' --rule '<what to do from the start>' --why '<why it "
    "fails without that>'`. " + HOW_TO_WORD + " Record nothing only if the memory already has it, or the failure had "
    "nothing to do with how this project works (a slip in the command, a one-off). Either way, end the turn by giving "
    "the person your answer once more as you gave it, with one line added only if you recorded something; do not "
    "mention this question. You will not be asked again."
)


class Failed(object):
    """One program of a command line, as it is kept: a hash, and its name when that is a plain word."""

    def __init__(self, text: str, name: str) -> None:
        self.hash = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
        self.name = name if _PLAIN_NAME.match(name) else ""

    def token(self, kind: str = "fail") -> str:
        """`lesson:` for a failure that read like a lesson, `fail:` for an unclear one, `soft:` for one that reads like the code's own report."""
        return kind + ":" + self.hash + (":" + self.name if self.name else "")


def programs(command: str) -> List[Failed]:
    """The programs of a command line whose failing could be a lesson, each with its first plain words ("npm run build")."""
    found = []  # type: List[Failed]
    seen = set()
    for words in scope.commands_in(command):
        name = os.path.basename(words[0])
        if not name or name in ANSWERS:
            continue
        first = []  # type: List[str]
        for word in words[1:3]:
            if not _PLAIN_WORD.match(word):
                break
            first.append(word)
        if name == "git" and first[:1] and first[0] in GIT_ANSWERS:
            continue
        text = " ".join([name] + first)
        if text not in seen:
            seen.add(text)
            found.append(Failed(text, name))
    return found


def _names_another_tool(output: str, names: Sequence[str]) -> bool:
    for family in FAMILIES:
        ours = [name for name in names if name in family]
        if not ours:
            continue
        for other in family - set(ours):
            if re.search(r"(?<![\w.-])%s(?![\w-])" % re.escape(other), output):
                return True
    return False


def kind(output: str, command: str) -> str:
    """Which group a failure belongs to: 'answer', 'code', 'lesson' or 'unclear'."""
    found = programs(command)
    if not found:
        return "answer"
    output = output[:MOST_TEXT]
    code = re.match(r"\s*Exit code (\d+)", output)
    if code and code.group(1) in ("126", "127"):
        return "lesson"  # the shell could not start the program at all
    names = [os.path.basename(words[0]) for words in scope.commands_in(command)]
    if _LESSON.search(output) or _names_another_tool(output, names):
        return "lesson"
    return "code" if _CODE.search(output) else "unclear"


KINDS = ("fail", "soft", "lesson")
NOTED = tuple(kind + ":" for kind in KINDS)


def _states(notes: Sequence[str]) -> Tuple[List[str], dict]:
    """The failures of a turn that are not settled: their hashes in order, and for each
    [name, edited since, worked again, kind of note, another command worked since]."""
    state = {}  # type: dict
    order = []  # type: List[str]
    for note in notes:
        parts = note.split(":")
        if note == "rec":  # something was recorded: what failed before it is settled
            state.clear()
            del order[:]
        elif note == "edit":  # a file was changed with Edit, Write or NotebookEdit
            for found in state.values():
                found[1] = True
        elif note == "ran":  # a command worked
            for found in state.values():
                found[4] = True
        elif parts[0] in KINDS and len(parts) >= 2:
            kind = parts[0]
            if parts[1] not in state:
                order.append(parts[1])
            elif state[parts[1]][3] == "lesson":
                kind = "lesson"  # it read like a lesson once in this turn: that stays
            state[parts[1]] = [parts[2] if len(parts) > 2 else "", False, False, kind, False]
        elif parts[0] == "ok" and len(parts) == 2 and parts[1] in state:
            for found in state.values():
                found[4] = True
            if state[parts[1]][1]:  # the code was changed in between, and now it works: the code was at fault
                del state[parts[1]]
                order.remove(parts[1])
            else:  # it works again and no file was edited: another step made it work, and that step may be the lesson
                state[parts[1]][2] = True
    return order, state


def open_failures(notes: Sequence[str]) -> List[Tuple[str, str]]:
    """From the notes of a turn: the failures (hash, name) that may still hold a lesson.

    Settled, and left out: a failure after which something was recorded, and one where a file
    was edited and the same program then worked (the code was fixed). Still open: a program
    that did not work again, and one that worked again with no file edited in between. A
    failure that read like the code's own report is open only in the second case.
    """
    order, state = _states(notes)
    return [(found, state[found][0]) for found in order if state[found][2] or state[found][3] != "soft"]


def found_the_way(notes: Sequence[str]) -> List[Tuple[str, str]]:
    """The open failures (hash, name) that read like a lesson and after which another command worked."""
    order, state = _states(notes)
    return [(found, state[found][0]) for found in order if state[found][3] == "lesson" and state[found][4]]


def waits_for_a_command(notes: Sequence[str]) -> bool:
    """Whether a failure that read like a lesson is open and no command has worked since."""
    _order, state = _states(notes)
    return any(found[3] == "lesson" and not found[4] for found in state.values())


def question(notes: Sequence[str]) -> str:
    """The question for the end of the turn, or "" when no failure of the turn is open."""
    waiting = open_failures(notes)
    if not waiting:
        return ""
    firm = found_the_way(notes)
    if not firm:
        return ASK_AT_THE_END % names_text(waiting)
    rest = [found for found in waiting if found not in firm and found[1] not in [name for _hash, name in firm]]
    return ASK_FIRMLY % (names_text(firm), " (%s failed as well)" % names_text(rest) if rest else "")


def still_failing(notes: Sequence[str]) -> List[str]:
    """The hashes of the programs whose last run in this turn failed."""
    order, state = _states(notes)
    return [found for found in order if not state[found][2]]


def names_text(failures: Sequence[Tuple[str, str]]) -> str:
    """'`npm` and one other command': the failed programs in words, without anything of their command lines."""
    names = []  # type: List[str]
    for _hash, name in failures:
        if name and name not in names:
            names.append(name)
    unnamed = sum(1 for _hash, name in failures if not name)
    parts = ["`%s`" % name for name in names[:4]]
    rest = unnamed + max(0, len(names) - 4)
    if rest:
        parts.append(("%d other command%s" if parts else "%d command%s") % (rest, "" if rest == 1 else "s"))
    return " and ".join([", ".join(parts[:-1]), parts[-1]]) if len(parts) > 1 else (parts[0] if parts else "a command")


def is_a_write(words: Optional[Sequence[str]]) -> bool:
    """Whether these words of an nsit command record something: after that, earlier failures are settled."""
    for word in (words or [])[1:]:
        if word in ("add", "update", "supersede"):
            return True
        if not word.startswith("-"):
            return False
    return False
