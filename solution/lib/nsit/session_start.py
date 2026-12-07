"""SessionStart hook: puts the project's memory in front of Claude when a session starts.

Claude Code adds what a SessionStart hook prints to Claude's context. It caps that text at
10,000 characters, so the index stays under BUDGET and says how many entries it left out.
"""
import os
import shlex
from typing import List, Tuple

from . import hookio, secretscan, shown
from .store import ENTRIES_DIR, STORE_DIR, Entry, Store

BUDGET = 9000
SKILL = "never-say-it-twice:remember"

HEADER = "# Project memory (never-say-it-twice)"
INTRO = (
    "%d %s agreed in earlier sessions of this project, kept in " + STORE_DIR + "/" + ENTRIES_DIR + "/ (one file each). "
    "Follow them. If one no longer fits the code, or its \"Until\" has already happened, tell the person and end it."
)
EMPTY = "Nothing is stored for this project yet."
SCOPED = (
    "Each of these applies only to the paths, commands or kind of work in its brackets. Leave it out of other work. "
    "You are given the entry again the first time you touch what it is about."
)
KEEPING = (
    "## Keeping the memory\n"
    "When the person decides or agrees something, states a rule or a habit, sets a temporary restriction, or corrects "
    "how you work, and a later session would need to know it, record it right away with the `" + SKILL + "` skill: "
    "what, why, who, where it applies and until when. When an entry stops being true, change or end it with the same "
    "skill. Entries live only in the store: do not copy them into CLAUDE.md."
)


def _sentence(text: str) -> str:
    text = text.strip()
    return text if text[-1:] in ".!?" else text + "."


def line(entry: Entry) -> str:
    """One entry as one line of the index."""
    text = "- "
    if entry.scoped:
        text += "[%s] " % entry.scope_text()
    text += "%s Why: %s" % (_sentence(entry.rule), _sentence(entry.why))
    if entry.until:
        text += " Until: %s" % _sentence(entry.until)
    return text + " (%s, %s; id: %s)" % (entry.who, entry.when, entry.id)


def render(entries: List[Entry], unreadable: List[Tuple[str, str]], withheld: List[Tuple[str, List[str]]], budget: int = BUDGET) -> str:
    """The text Claude gets: active entries, newest first, everywhere-rules before scoped ones."""
    notes = []
    for entry_id, kinds in withheld:
        notes.append(
            "- Not shown: %s.md looks like it holds a secret (%s). Tell the person, so they can fix or remove the "
            "file; do not repeat its text anywhere." % (entry_id, "; ".join(kinds))
        )
    for name, problem in unreadable:
        notes.append("- Not loaded: %s %s. Tell the person." % (name, problem))
    tail = ("\n\n## Needs attention\n" + "\n".join(notes) if notes else "") + "\n\n" + KEEPING
    if not entries:
        return HEADER + "\n\n" + EMPTY + tail

    newest_first = sorted(entries, key=lambda entry: (entry.when, entry.id), reverse=True)
    everywhere = [entry for entry in newest_first if not entry.scoped]
    scoped = [entry for entry in newest_first if entry.scoped]
    head = HEADER + "\n\n" + INTRO % (len(entries), "entry" if len(entries) == 1 else "entries")
    left_out = "\n\n%d more not shown here: run `nsit list`."
    room = budget - len(head) - len(tail) - len(left_out) - 8
    body = ""
    shown = 0
    for title, group in (("## Everywhere", everywhere), ("## Only where stated\n" + SCOPED, scoped)):
        section = ""
        for entry in group:
            text = "\n" + line(entry)
            if len(body) + len(section) + len(text) + len(title) + 2 > room:
                break
            section += text
            shown += 1
        if section:
            body += "\n\n" + title + section
    missing = len(entries) - shown
    return head + body + (left_out % missing if missing else "") + tail


def _pass_on_root(env: dict, root: str) -> None:
    """Tell later `nsit` calls which folder this session's store is in.

    Claude Code runs the lines of CLAUDE_ENV_FILE before each Bash command of the session, so the
    write command finds the same folder even after Claude has changed directory.
    """
    path = env.get("CLAUDE_ENV_FILE")
    if not path:
        return
    text = "export NSIT_PROJECT_DIR=%s\n" % shlex.quote(root)
    try:
        existing = ""
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="replace") as handle:
                existing = handle.read()
        if text in existing:
            return
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(("" if not existing or existing.endswith("\n") else "\n") + text)
    except OSError:
        pass


def _start_again(call: dict, env: dict) -> None:
    """After a compaction or /clear nothing given earlier is in front of Claude: scoped entries may come up again."""
    try:
        if call.get("source") in ("startup", "clear", "compact"):
            shown.forget(env, call.get("session_id"))
        shown.sweep(env)
    except Exception:
        pass


def run(stdin_text: str, env: dict, out) -> int:
    given = hookio.given(stdin_text)
    root = hookio.project_root(given, env)
    entries, unreadable = Store(root).load()
    known = secretscan.project_secrets(root, env)
    listed = []  # type: List[Entry]
    withheld = []  # type: List[Tuple[str, List[str]]]
    for entry in entries:
        if entry.status != "active":
            continue
        kinds = secretscan.scan_all(entry.texts(), known)
        if kinds:
            withheld.append((entry.id, kinds))
        else:
            listed.append(entry)
    out.write(render(listed, unreadable, withheld) + "\n")
    _pass_on_root(env, root)
    _start_again(given, env)
    return 0
