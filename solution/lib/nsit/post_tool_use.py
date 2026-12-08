"""PostToolUseFailure and PostToolUse hooks: what a failed command may teach, and whether a rule was broken.

Claude Code runs PostToolUseFailure when a Bash command ends with a non-zero exit code (the
hook is given the command line and, as `error`, "Exit code N" and the output), and PostToolUse
when it ends with zero. failures.py decides whether a failure is worth a question.

PostToolUse also runs after Edit, Write and NotebookEdit. A call that guard.py let through
although it breaks a rule, after the reminder, is counted here, once it has really run.

  after a failure   a failure that reads like a lesson gets a note for Claude, once per program
                    in a session; every failure that is not an answer is noted for the turn,
                    with its group.
  a hidden failure  a call that ended with 0 because its line hides the exit code (`make test
                    2>&1 | tail -20`), and whose output shows that a program failed, is a
                    failure like any other (failures.py says which signs count).
  an entry saved    after an `nsit add`, `update` or `supersede` of the main conversation, the
                    id of the entry is noted for the session: it wrote the entry itself, so a
                    matching command is not held back for it (recall.py).
  after a success   it is noted that a program which failed earlier in the turn works now, that
                    a file was edited (Edit, Write, NotebookEdit), that an `nsit` command
                    recorded something, or that some command worked after a failure that read
                    like a lesson: from these the Stop hook tells a fixed bug from a lesson, and
                    chooses how firmly to ask.

Nothing of the command line or of the output is kept: see failures.py.
"""
import re
from typing import Optional, Tuple

from . import approve, failures, guard, hookio, shown
from .shown import Shown, Turn

_SAVED = re.compile(r"(?m)^(?:saved|updated) ([a-z0-9][a-z0-9-]{0,62}) \(")  # what `nsit` prints after a write


def _turn(call: dict, env: dict) -> Turn:
    return Turn(env, call.get("session_id"), call.get("prompt_id"))


def _noted(call: dict, env: dict, found, group: str) -> Optional[str]:
    """Note for the turn that these programs failed. Returns the note for Claude when it reads like a lesson not asked about yet."""
    agent = call.get("agent_id")
    if not agent:  # the question at the end of the turn goes to the main conversation only
        _turn(call, env).add([program.token({"code": "soft", "lesson": "lesson"}.get(group, "fail")) for program in found])
    if group != "lesson":
        return None
    asked = Shown(env, call.get("session_id"), agent, kind="fails")
    new = [program.hash for program in found if program.hash not in asked.ids()]
    if not new or not asked.add(new):
        return None
    return failures.ASK


def after_failure(call: dict, env: dict) -> Optional[str]:
    """The note for Claude after a failed Bash command, or None."""
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    output = call.get("error")
    if call.get("tool_name") != "Bash" or not isinstance(command, str) or call.get("is_interrupt"):
        return None
    group = failures.kind(output if isinstance(output, str) else "", command)
    if group == "answer":
        return None
    return _noted(call, env, failures.programs(command), group)


def after_hidden_failure(call: dict, env: dict) -> Tuple[bool, Optional[str]]:
    """For a Bash call that ended with 0: (whether its line hid a failure that its output shows, the note for Claude).

    Claude Code hands this hook the output as `tool_response`, with `stdout` and `stderr`.
    It is read here and nowhere kept.
    """
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    response = call.get("tool_response")
    if call.get("tool_name") != "Bash" or not isinstance(command, str) or not isinstance(response, dict) or response.get("interrupted"):
        return False, None
    output = "\n".join(text for text in (response.get("stdout"), response.get("stderr")) if isinstance(text, str) and text)
    found = failures.hidden_failure(command, output)
    if not found:
        return False, None
    group = failures.kind(output[-failures.MOST_TEXT:], command)
    return True, _noted(call, env, found, "unclear" if group == "answer" else group)


def saved_here(call: dict, env: dict) -> None:
    """Note the entries this session has just saved itself with `nsit add`, `update` or `supersede`.

    Claude wrote them a moment ago, so it has them in front of it: recall.py then gives such an
    entry as a note with the result of a matching command and does not hold the command back.
    The id is read from what `nsit` printed ("saved <id> (", "updated <id> ("). A subagent's
    save is not noted: the main conversation did not write it.
    """
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    response = call.get("tool_response")
    if call.get("agent_id") or call.get("tool_name") != "Bash" or not isinstance(command, str) or not isinstance(response, dict):
        return
    printed = response.get("stdout")
    if not isinstance(printed, str) or not any(failures.is_a_write(words) for words in approve.nsit_commands(command)):
        return
    ids = _SAVED.findall(printed)
    if ids:
        shown.note_saved(env, call.get("session_id"), ids)


def after_success(call: dict, env: dict) -> None:
    """Note what tells a fixed bug from a lesson: a file was edited, a program that failed works now, something was recorded."""
    if call.get("agent_id"):
        return
    tool = call.get("tool_name")
    tool_input = call.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if tool not in guard.CHANGE_TOOLS and not (tool == "Bash" and isinstance(command, str)):
        return
    turn = _turn(call, env)
    notes = turn.read()
    if not any(note.startswith(failures.NOTED) for note in notes):
        return
    if tool in guard.CHANGE_TOOLS:
        if notes[-1:] != ["edit"]:
            turn.add(["edit"])
        return
    if any(failures.is_a_write(words) for words in approve.nsit_commands(command)):
        turn.add(["rec"])
        return
    failing = failures.still_failing(notes)
    ran = failures.programs(command)
    works = ["ok:" + program.hash for program in ran if program.hash in failing]
    if not works and ran and failures.waits_for_a_command(notes):
        works = ["ran"]  # a command worked after a failure that read like a lesson
    if works:
        turn.add(works)


def _broken(call: dict, env: dict) -> Optional[str]:
    """The note for Claude when the call that just ran broke a rule after the reminder."""
    try:
        return guard.after_tool(call, env, hookio.project_root(call, env))
    except Exception:
        return None


def _started(call: dict) -> bool:
    """Whether a failed Bash command ran at all: 126 and 127 mean the shell could not start it."""
    output = call.get("error")
    code = re.match(r"\s*Exit code (\d+)", output) if isinstance(output, str) else None
    return call.get("tool_name") == "Bash" and not call.get("is_interrupt") and code is not None and code.group(1) not in ("126", "127")


def run_failure(stdin_text: str, env: dict, out) -> int:
    try:
        call = hookio.given(stdin_text)
        texts = []
        try:
            texts.append(after_failure(call, env))
        except Exception:  # one job's fault never costs the other
            pass
        if _started(call):
            texts.append(_broken(call, env))
        text = "\n\n".join(found for found in texts if found)
        if text:
            hookio.answer(out, "PostToolUseFailure", {"additionalContext": text})
    except Exception:  # the session goes on as if this hook were not there
        pass
    return 0


def run(stdin_text: str, env: dict, out) -> int:
    try:
        call = hookio.given(stdin_text)
        texts = []
        try:
            saved_here(call, env)
        except Exception:  # one job's fault never costs the others
            pass
        try:
            hidden, note = after_hidden_failure(call, env)
            texts.append(note)
            if not hidden:
                after_success(call, env)
        except Exception:
            pass
        texts.append(_broken(call, env))
        text = "\n\n".join(found for found in texts if found)
        if text:
            hookio.answer(out, "PostToolUse", {"additionalContext": text})
    except Exception:
        pass
    return 0
