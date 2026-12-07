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

A failure that the command line hides. `make test 2>&1 | tail -20` ends with 0 whatever `make`
did: the exit code is that of `tail`, and Claude Code then runs the PostToolUse hook, not the
failure one. So a call that ended well is looked at too, when its line can hide an exit code (a
pipe, `;`, `||`, a new line) and the hidden part runs a program that is not an answer. It is
taken as a failure only on a sign that a failed program prints and a passing one does not:
`make: *** [...] Error 1`, "command not found", "No module named", npm's error lines, a test
runner's line for a failed run, an exception or an error line that the output ends on, the
words of the line's own `|| echo "failed"`. A linter's list of findings is no sign: it is
printed the same when the linter is set up not to fail. Never on the bare words
"error", "failed" or "warning", and never when the line only reads text (`cat build.log |
tail`, `grep -rn "No module named" .`, `docker logs api | tail`). From there on it is a
failure like any other, of the program that the sign speaks of, or of the hidden ones.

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
    journalctl dmesg less more zcat bzcat xzcat zless bat strings od hexdump xxd nl tac column fold rev
    """.split()
)
GIT_ANSWERS = frozenset(
    "diff grep status log show ls-files rev-parse show-ref merge-base cat-file branch tag check-ignore ls-remote config describe blame remote reflog shortlog".split()
)
# The same for other programs: what only shows or lists, by the first one or two words after the name.
SHOWS_ONLY = {
    "git": GIT_ANSWERS,
    "docker": frozenset(("logs", "ps", "images", "inspect", "compose logs", "compose ps", "compose config")),
    "docker-compose": frozenset(("logs", "ps", "config")),
    "podman": frozenset(("logs", "ps", "images", "inspect")),
    "kubectl": frozenset(("logs", "describe", "get")),
    "gh": frozenset(("run view", "run list", "pr view", "pr list", "pr checks", "pr diff", "issue view", "issue list", "api")),
    "heroku": frozenset(("logs",)),
    "pm2": frozenset(("logs", "list", "status")),
    "systemctl": frozenset(("status",)),
    "npm": frozenset(("ls", "list", "view", "outdated", "audit")),
    "pnpm": frozenset(("ls", "list", "outdated", "audit", "why")),
    "yarn": frozenset(("list", "outdated", "audit", "why")),
    "pip": frozenset(("list", "show", "freeze", "check")),
    "pip3": frozenset(("list", "show", "freeze", "check")),
}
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
        command\s+not\s+found | :\s+not\s+found\s*$ | is\s+not\s+recognized\s+as | is\s+not\s+a\s+\w+\s+command | no\s+such\s+(?:command|subcommand|task|target|recipe|script)
      | unknown\s+(?:[\w-]+\s+)?(?:command|subcommand|option|flag|argument|script|target|task) | unrecogni[sz]ed\s+(?:option|argument|arguments|command|subcommand)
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
HEAD_TEXT, END_TEXT = 2000, 6000  # how much of a good call's output is read for signs of a hidden failure

HOW_TO_WORD = (
    "Word the rule as the working way from the start, so that following it avoids the failure, not as a reaction to "
    "it. Right: \"Run make setup before make test.\" Wrong: \"If make test fails, run make setup.\" When more than one "
    "thing failed on the way, the rule is the whole working way from the start."
)
EVERY_COMMAND = (
    "Give `--command` once for each command that failed on the way, not only the first (`--command 'pytest' --command "
    "'make test'`): the entry comes up only for the commands it names."
)
ASK = (
    "Project memory (never-say-it-twice): this command failed in a way that may say how this project really works "
    "(the wrong tool, a missing step, the wrong folder, a setting). Once you know what works, record it, so that the "
    "next session does not start with the same failure: `nsit add --source failure --command '<the first words of the "
    "command that failed>' --rule '<what to do from the start>' --why '<why it fails without that>'`. " + EVERY_COMMAND + " "
    + HOW_TO_WORD + " If the code was at fault, or it was a one-off, record nothing."
)
ASK_AT_THE_END = (
    "Asked once by the never-say-it-twice plugin, before this turn ends: %s failed in this turn, and nothing was recorded "
    "in the project memory since. (A command that worked later counts too when no file was edited in between: then "
    "another step made it work.) If the failure showed how this project really works (the wrong tool, a missing step, "
    "the wrong folder, a setting) and you know what works, record it now with the `never-say-it-twice:remember` "
    "skill: `nsit add --source failure --command '<the first words of the command that failed>' --rule '<what to do "
    "from the start>' --why '<why it fails without that>'`. " + EVERY_COMMAND + " " + HOW_TO_WORD + " If there is nothing to record (the code "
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
    "fails without that>'`. " + EVERY_COMMAND + " " + HOW_TO_WORD + " Record nothing only if the memory already has it, or the failure had "
    "nothing to do with how this project works (a slip in the command, a one-off). Either way, end the turn by giving "
    "the person your answer once more as you gave it, with one line added only if you recorded something; do not "
    "mention this question. You will not be asked again."
)


class Failed(object):
    """One program of a command line, as it is kept: a hash, and its name when that is a plain word."""

    def __init__(self, text: str, name: str) -> None:
        self.hash = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]
        self.name = name if _PLAIN_NAME.match(name) else ""
        self.words = text.split() or [""]  # in memory only: never written anywhere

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
        shows = SHOWS_ONLY.get(name)
        if shows and first and (first[0] in shows or " ".join(first) in shows):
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


# --- a failure that the command line hides ---------------------------------------------------


def _cut(line: str) -> List[Tuple[str, str]]:
    """A shell line cut at its operators: (text, the operator after it), with `|`, `||`, `&&`, `;` and "" at the end.

    Quotes are honoured, a here-document's text is left out, a new line and a lone `&` read as `;`.
    """
    parts = []  # type: List[Tuple[str, str]]
    start = index = 0
    end = len(line)
    while index < end:
        char = line[index]
        step, operator = 1, None
        if char == "'":
            close = line.find("'", index + 1)
            step = (end if close < 0 else close + 1) - index
        elif char == '"':
            close = index + 1
            while close < end and line[close] != '"':
                close += 2 if line[close] == "\\" else 1
            step = close + 1 - index
        elif char == "\\":
            step = 2
        elif char == "#" and (index == 0 or line[index - 1] in " \t\n;"):
            stop = line.find("\n", index)
            step = (end if stop < 0 else stop) - index
        elif char == "<" and line[index + 1:index + 2] == "<":
            line, place = scope._without_here_document(line, index)
            end = len(line)
            step = max(place - index, 2)
        elif char == "|":
            if line[index + 1:index + 2] == "|":
                step, operator = 2, "||"
            elif line[index - 1:index] != ">" or index == 0:  # `>|` writes a file
                step, operator = (2 if line[index + 1:index + 2] == "&" else 1), "|"
        elif char == "&":
            if line[index + 1:index + 2] == "&":
                step, operator = 2, "&&"
            elif line[index - 1:index] != ">" and line[index + 1:index + 2] != ">":  # not `2>&1`, `&>`
                operator = ";"
        elif char in ";\n":
            operator = ";"
        if operator:
            parts.append((line[start:index], operator))
            start = index + step
        index += step
    parts.append((line[start:], ""))
    while parts and not parts[-1][0].strip():
        parts.pop()
    return parts


def hidden_programs(command: str) -> List[Failed]:
    """The programs of a line whose failing would not show in the line's exit code.

    Hidden: a stage of a pipeline that is not its last, whatever stands before a `||`, and
    every statement but the last (`;`, a new line). In `make setup && make test | tail`, only
    `make test` is: had `make setup` failed, the line would have failed with it.
    """
    parts = _cut(command)
    found = []  # type: List[Failed]
    seen = set()
    for place, (text, operator) in enumerate(parts):
        hidden = operator == "|"
        for _later, after in parts[place:]:
            if after == "||" or (after == ";"):
                hidden = True
            if after == ";":
                break
        if not hidden or re.match(r"\s*(?:for|select|case)\s", text):  # `for f in a b` is no command
            continue
        for program in programs(text):
            if program.hash not in seen:
                seen.add(program.hash)
                found.append(program)
    return found


_NODE = ("npm", "npx", "pnpm", "yarn", "bun", "node")
_PYTHON = ("python", "python3", "py", "pytest", "pip", "pip3", "tox", "nox", "poetry", "uv")
# What a failed program prints and a passing one does not, and the programs each sign speaks of (none: any).
_SIGNS = tuple(
    (re.compile(pattern, re.MULTILINE), names)
    for pattern, names in (
        (r"^g?make(?:\[\d+\])?: \*\*\* (?:\[[^\]\n]*?:\s*(?P<target>[^\]\s:]+)\]\s)?", ("make", "gmake")),
        (r"(?:^|:\s)(?:line \d+: |\d+: )?(?P<name>[A-Za-z0-9_./+-]+): (?:command not found|not found)\s*$", ()),
        (r"^(?:/[\w/]+/)?(?:ba|z|da|k)?sh: (?:line \d+: |\d+: )?(?P<name>[^\n:]+): (?:No such file or directory|Permission denied)\s*$", ()),
        (r"^command not found: (?P<name>\S+)\s*$", ()),  # zsh
        (r"\bNo module named ['\"]?(?P<name>[A-Za-z_][\w]*)", _PYTHON),
        (r"^(?:ModuleNotFoundError|ImportError): ", _PYTHON),
        (r"^\S*python[\d.]*: can't open file ", _PYTHON),
        (r"^npm (?:ERR!|error)(?:\s|$)", ("npm", "npx")),
        (r"\bERR_PNPM_\w+|^\s*ELIFECYCLE\s+Command failed", ("pnpm",)),
        (r"^error Command failed with exit code [1-9]", ("yarn",)),
        (r"\b[Mm]issing script:? ", _NODE),
        (r"^error: script \"[^\"\n]+\" exited with code [1-9]", ("bun",)),
        (r"^Error: Cannot find module |^Error \[ERR_MODULE_NOT_FOUND\]|^Node\.js v\d+\.\d+\.\d+\s*\Z", _NODE),
        (r"\berror TS\d+: ", _NODE + ("tsc",)),
        (r"^FAILED \((?:errors|failures|unexpected successes)=\d+", ()),  # unittest
        (r"^=+ (?:[^=\n]*, )?[1-9]\d* (?:failed|errors?)\b[^=\n]* in [\d.]+s", _PYTHON),  # pytest's last line
        (r"^ERROR: (?:file or directory not found|usage): ", _PYTHON),
        (r"^\s*Tests?(?: Suites| Files)?:?\s+[1-9]\d* failed\b", _NODE + ("jest", "vitest")),
        (r"^FAIL\t|^--- FAIL: |^FAIL\s*$|^exit status [1-9]\d*\s*$|^panic: ", ("go",)),
        (r"^error: could not compile |^error: test failed|^test result: FAILED|^error\[E\d+\]: |^error: no such (?:sub)?command", ("cargo", "rustc")),
        (r"^BUILD FAILED\b|^FAILURE: Build failed|^BUILD FAILURE\b|^\[ERROR\] (?:Failed to execute goal|COMPILATION ERROR)", ("gradle", "gradlew", "mvn", "mvnw", "ant")),
        (r"^fatal: ", ("git",)),
        (r"^ERROR: (?:Could not find a version|No matching distribution|Could not open requirements file|Could not install packages)|^error: externally-managed-environment", _PYTHON),
        (r"\bCannot connect to the Docker daemon\b|^Error response from daemon: |^no configuration file provided: not found", ("docker", "docker-compose", "podman")),
        (r"^\S+:\d+:\d+: (?:fatal )?error: ", ()),  # a compiler
        (r"^rake aborted!|\bCould not locate Gemfile\b|^Error: Could not find or load main class ", ()),
        (r"^E: (?:Unable to locate package|Could not open lock file)", ()),
        (r"^Segmentation fault\b|\(core dumped\)\s*$", ()),
        (r"^go: [^\n]*\b(?:not found|no such file|cannot find|unknown)\b|^# [\w./@-]+\n\S+\.go:\d+:\d+: ", ("go",)),
        (r"\berror (?:CS|MSB|NU|NETSDK|FS|BC)\d+: |^Build FAILED\.|^\s+[1-9]\d* Error\(s\)\s*$", ("dotnet", "msbuild")),
        (r"^[│╷] Error: ", ("terraform", "tofu")),
        (r"^FAILED \S+::\S+|^[1-9]\d* (?:failed|errors?)(?:, \d+ \w+)* in [\d.]+s\b", _PYTHON),  # pytest -q
        (r"^error during build:|^[x✗✘] Build failed in ", _NODE + ("vite",)),
        (r"^\s?FAIL\s{1,2}\S+\.(?:test|spec)\.\w+", _NODE + ("jest", "vitest")),
        (r"^error Command \"[^\"\n]+\" not found\.|\bThis is not the tsc command you are looking for\b", _NODE),
        (r"^Could not open input file: |^FAILURES!\s*$|^ERRORS!\s*$|^Tests: \d+, Assertions: \d+, (?:Errors: \d+, )?Failures: [1-9]", ("php", "phpunit", "composer")),
        (r"^service \"[^\"\n]+\" is not running", ("docker", "docker-compose")),
        (r"^\d+ examples?, [1-9]\d* failures?\b", ("rspec", "bundle", "rake")),
        (r"^\s*[1-9]\d* (?:tests? )?failed\s*$", ()),  # a runner's count of failed tests, on a line of its own
    )
)
# "error: unknown option '--fast'", "prog: unrecognized arguments: -x", "git: 'psuh' is not a git command". The words
# alone are as often what a passing run prints about its tests ("✓ rejects an invalid option"), so this sign counts
# only in the form a failed program gives it, not on a line that reports a passed test, and not when the output
# ends on a runner's line for a run that passed.
_WRONG_USE = re.compile(
    r"(?m)^(?:[\w./+-]+: )?(?:(?:error|fatal|Error|ERROR): )?(?:[Uu]nknown|[Uu]nrecogni[sz]ed|[Ii]nvalid) (?:[\w-]+ )?(?:command|subcommand|option|flag|argument)s?"
    r"(?=\s*[:'\"`-]|\s+\S+\s*$|\s*$)|\bis not a \w+ command\b|\bis not recognized as\b"
)
_REPORTS_A_PASS = re.compile(r"[✓✔√]|\bPASS(?:ED)?\b|\bpassed\b|\.\.\.\s*ok\s*$|\bok\s*$|^\s*ok\b")
_A_RUN_THAT_PASSED = re.compile(
    r"^OK\b(?: \(.*\))?\s*$|^\s*Tests?(?: Suites| Files)?:?\s+(?!.*\bfailed\b).*\b\d+ passed\b|^=*\s*\d+ passed\b(?!.*\b(?:failed|errors?)\b)"
    r"|\ball (?:\d+ )?(?:checks|tests|specs) passed\b|^test result: ok\.|^ok\s+\S+\s+[\d.]+s|^PASS\s*$|^\d+ examples?, 0 failures\b"
)


def _says_wrong_use(output: str) -> bool:
    """Whether a failed program says it was called the wrong way: an unknown or invalid command, option, flag or argument."""
    ending = [line for line in output.splitlines() if line.strip()][-3:]
    if any(_A_RUN_THAT_PASSED.search(line) for line in ending):
        return False
    for match in _WRONG_USE.finditer(output):
        line = output[output.rfind("\n", 0, match.start()) + 1:].split("\n", 1)[0]
        if not _REPORTS_A_PASS.search(line):
            return True
    return False


_STATUS = re.compile(r"(?im)^\s*(?:exit(?:[ _-]?(?:code|status))?|rc|status)\s*[=:]\s*[1-9]\d*\s*$")
_ASKS_STATUS = re.compile(r"\$\?|PIPESTATUS|pipestatus")
_ENDED_IN_AN_EXCEPTION = re.compile(r"^[A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt)\b(?::.*)?$|^Error: .+$")
_INSIDE_A_TRACE = re.compile(r"^Traceback \(most recent call last\):|^\s+File \".*\", line \d+|^\s+at .+\(.+:\d+:\d+\)|^\s+at \S+ \(.*\)$")


def _ended_in_an_exception(lines: Sequence[str]) -> bool:
    """Whether the output ends in an exception that nothing caught: a trace, then the error as the last line."""
    last = [line for line in lines if line.strip()]
    while len(last) > 1 and (last[-1][:1] in " \t" or re.match(r"^\(.*\)$", last[-1])):
        last.pop()  # a hint set in below the error, a note in brackets
    last = last[-8:]
    if not last or not _ENDED_IN_AN_EXCEPTION.match(last[-1]):
        return False
    return any(_INSIDE_A_TRACE.match(line) for line in last[:-1]) or re.match(r"^(?:[a-z_]\w*\.)+[A-Z]\w*(?:Error|Exception): ", last[-1]) is not None


_AN_ERROR_LINE = re.compile(r"^(?:[A-Za-z][\w.+-]*\s?: )?(?:fatal |FATAL )?(?:error|Error|ERROR|fatal|FATAL)(?: [A-Z]+\d+)?: \S")


def _ended_on_an_error(lines: Sequence[str]) -> bool:
    """Whether the last thing the output says is an error line: "error: could not find `Cargo.toml`", "psql: error: ...".

    Lines set in below it (a hint, "Caused by: ...") belong to it. A passing run ends on its summary.
    """
    said = [line for line in lines if line.strip()]
    while len(said) > 1 and said[-1][:1] in " \t":
        said.pop()
    return bool(said) and _AN_ERROR_LINE.match(said[-1]) is not None


def _said_so_itself(hidden: Sequence[Failed], output: str) -> List[Failed]:
    """The hidden programs that report an error under their own name: "psql: error: ...", "gcc: fatal error: ..."."""
    found = []
    for program in hidden:
        name = os.path.basename(program.words[0])
        if name and re.search(r"(?m)^%s: (?:fatal )?(?:error|fatal)\b" % re.escape(name), output):
            found.append(program)
    return found


def _fallback_ran(command: str, output: str) -> List[Failed]:
    """`make lint || echo "lint failed"`, and the output ends with "lint failed": what stands before the `||` failed."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    parts = _cut(command)
    for place, (_text, operator) in enumerate(parts[:-1]):
        if operator != "||" or not lines:
            continue
        said = scope.commands_in(parts[place + 1][0])
        if not said or said[0][0] not in ("echo", "printf") or len(said[0]) < 2:
            continue
        words = " ".join(word for word in said[0][1:] if not word.startswith("-")).replace("\\n", "").strip()
        if not words or "$" in words or words != lines[-1]:
            continue
        first = place
        while first > 0 and parts[first - 1][1] != ";":
            first -= 1
        found = [program for text, _operator in parts[first:place + 1] for program in programs(text)]
        if found:
            return found
    return []


def hidden_failure(command: str, output: str) -> List[Failed]:
    """For a Bash call that ended with 0: the programs whose failure its line hid and its output shows. [] when none.

    The programs are those the sign speaks of (`make: ***` of `make`, "pytest: command not
    found" of `pytest`) when one of them is among the hidden ones, otherwise all hidden ones.
    """
    hidden = hidden_programs(command)
    if not hidden or not output:
        return []
    if len(output) > HEAD_TEXT + END_TEXT:  # a failed program says so where its output ends, or right at the start
        output = output[:HEAD_TEXT] + "\n" + output[-END_TEXT:]
    spoken, found = set(), False  # type: Tuple[set, bool]
    targets = []  # type: List[str]
    for pattern, names in _SIGNS:
        for match in pattern.finditer(output):
            found = True
            spoken.update(names)
            named = match.groupdict().get("name")
            if named:
                spoken.add(os.path.basename(named.strip()))
            if match.groupdict().get("target"):
                targets.append(match.group("target"))
    if not found:
        ran = _fallback_ran(command, output) or _said_so_itself(hidden, output)
        if ran:
            return ran
        lines = output.splitlines()
        found = (
            bool(_ASKS_STATUS.search(command) and _STATUS.search(output))
            or _ended_in_an_exception(lines)
            or _ended_on_an_error(lines)
            or _says_wrong_use(output)
        )
    if not found:
        return []
    meant = [program for program in hidden if program.name in spoken or os.path.basename(program.words[0]) in spoken]
    if targets:
        of_target = [program for program in meant if any(target in program.words[1:] for target in targets)]
        meant = of_target or meant
    return meant or hidden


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
