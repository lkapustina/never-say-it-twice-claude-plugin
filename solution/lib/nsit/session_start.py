"""SessionStart hook: puts the project's memory in front of Claude when a session starts.

Claude Code adds what a SessionStart hook prints to Claude's context. It caps that text at
10,000 characters, so the index stays under BUDGET and says how many entries it left out.
"""
import datetime
import os
import shlex
from typing import List, Optional, Sequence, Tuple

from . import hookio, instructions, secretscan, shown, stale, until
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
ENDED = (
    "## Ended at the start of this session\n"
    "The plugin ended what is listed here, because its \"Until\" was reached. It no longer applies: do not follow it. "
    "Tell the person in one line. If it should still hold, add it again with a new end."
)
NOT_ENDED = (
    "- `%s` has reached its \"Until\" (%s) and no longer applies, but its file could not be changed (%s). "
    "Tell the person, so they can fix or remove the file."
)
STALE_MARK = " Stale: see \"Needs attention\"."
STALE = (
    "- Stale: these entries are about paths that match no file any more. For each, give the entry the paths its files "
    "have now with `nsit update <id> --path '...'` (the scope you pass replaces the old one, so repeat what should stay), "
    "or end it with `nsit retire <id> --why '...'` if the rule has no place any more. Tell the person which you did."
)
CLAUDE_MD_GONE = (
    "- `%s` names paths that are no longer there: %s. Put them right in that file with the Edit tool (the new place, "
    "or remove the line if it has no place any more) and tell the person in one line; the plugin never changes that file."
)
SHORT_SCOPED = (
    "To keep this list short, the scoped entries are given in few words here: each comes in full, with its reason, "
    "the first time you touch what it is about, and `nsit show <id>` prints one."
)
SHORT_ALL = (
    "To keep this list short, the entries are given in few words here: the rule, where it applies and its id. "
    "`nsit show <id>` prints one in full, with the reason and who decided."
)
LEFT_OUT = (
    "%d more %s not listed here, %d of them for everywhere: there are more entries than fit. `nsit list` shows all. "
    "A scoped entry is still given to you in full the first time you touch what it is about. Tell the person that the "
    "memory has grown large; `nsit tidy` shows what can go."
)
UNTIDY = (
    "- The instructions are in two places, this memory and the project's instruction files, and must not say one thing "
    "twice or two different things. These lines were found by their words. Read each, then remove or shorten the line in "
    "the file with the Edit tool, or change the entry with `nsit`; leave what is about something else. Tell the person "
    "in one line per change."
)
IDLE = (
    "- %d scoped %s not come up for a month or more. `nsit tidy` lists them. Propose to the person which could be "
    "retired; retire none on your own."
)
MOST_NOTES = 6  # of each kind; the rest are counted
MOST_STALE = 10
MOST_UNTIDY = 5
KEEPING = (
    "## Keeping the memory\n"
    "When the person decides or agrees something, states a rule or a habit, sets a temporary restriction, or corrects "
    "how you work, and a later session would need to know it, record it right away with the `" + SKILL + "` skill: "
    "what, why, who, where it applies and until when. A wish that is passed on from someone counts as well, also "
    "without words like \"we agreed\": \"Marta wants handlers to return plain dicts\", \"Oleg asked us to keep the "
    "v1 endpoints\" and \"Anna prefers one commit per PR\" are entries, with that person as who. "
    "A request that is only about the task at hand is not an entry, "
    "even when it says \"always\" or \"never\". When a command failed because of how this project works and you "
    "found what works, record that too. When the person says a rule was broken again, turn that rule's block on. "
    "Run every `nsit` command as one Bash call on its own, with nothing chained before or after it (`&&`, `;`, a "
    "pipe): only then is it let through. "
    "When an entry stops being true, change or end it with the same skill; an entry marked BLOCKED is changed only "
    "when the person asks for it. Entries live only in the store: do not copy them into CLAUDE.md. When `nsit` shows "
    "you lines of CLAUDE.md on the subject of an entry, do what it says about them: the project must not say one "
    "thing twice, or two different things."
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
    if entry.instead:
        text += " Instead: %s" % _sentence(entry.instead)
    if entry.until:
        text += " Until: %s" % _sentence(entry.until)
        if until.ends_by_itself(entry):
            text += " The plugin ends it then."
    if entry.blocked:
        count = entry.times_broken
        broken = " (broken %d time%s%s)" % (count, "" if count == 1 else "s", ", last on " + entry.broken_last if entry.broken_last else "") if count else ""
        text += " BLOCKED: %s is denied by the plugin%s." % (entry.breaks_text(), broken)
    elif entry.guarded:
        text += " Breaks it: %s%s." % (entry.breaks_text(), " (the person lifted its block)" if entry.block == "off" else "")
    return text + " (%s, %s; id: %s)" % (entry.who, entry.when, entry.id)


def short(entry: Entry) -> str:
    """One entry in few words, for when the index has to save room: the rule, where it applies, its end, its id."""
    text = "- "
    if entry.scoped:
        text += "[%s] " % entry.scope_text()
    text += _sentence(entry.rule)
    if entry.until:
        text += " Until: %s" % _sentence(entry.until)
    if entry.blocked:
        text += " BLOCKED: %s is denied by the plugin." % entry.breaks_text()
    return text + " (id: %s)" % entry.id


def _counted(lines: List[str], most: int = MOST_NOTES) -> List[str]:
    return lines[:most] + (["- And %d more of the same kind." % (len(lines) - most)] if len(lines) > most else [])


def _first(entries: Sequence[Entry]) -> List[Entry]:
    """Blocked entries first, then the newest."""
    newest = sorted(entries, key=lambda entry: (entry.when, entry.id), reverse=True)
    return [entry for entry in newest if entry.blocked] + [entry for entry in newest if not entry.blocked]


def render(
    entries: List[Entry],
    unreadable: List[Tuple[str, str]],
    withheld: List[Tuple[str, List[str]]],
    budget: int = BUDGET,
    ended: Sequence[until.Ended] = (),
    outdated: Sequence[Tuple[Entry, List[stale.Finding]]] = (),
    gone: Sequence[Tuple[str, stale.Finding]] = (),
    untidy: Sequence[str] = (),
    idle: int = 0,
) -> str:
    """The text Claude gets: the active entries, rules for everywhere before scoped ones, blocked and newest first.

    It has to stay under Claude Code's cap for a hook's output. When the entries do not fit in full,
    room is saved in steps: scoped entries in short form (each is given in full when it comes
    up), then all entries in short form, and only then are entries left out and counted, scoped
    ones first.
    """
    notes = []
    for entry_id, kinds in withheld:
        notes.append(
            "- Not shown: %s.md looks like it holds a secret (%s). Tell the person, so they can fix or remove the "
            "file; do not repeat its text anywhere." % (entry_id, "; ".join(kinds))
        )
    for name, problem in unreadable:
        notes.append("- Not loaded: %s %s. Tell the person." % (name, problem))
    notes += [NOT_ENDED % (item.entry.id, item.reason, item.problem) for item in ended if item.problem]
    stale_lines = []
    for entry, findings in outdated:
        paths = ", ".join(finding.text() for finding in findings[:4]) + (" and %d more" % (len(findings) - 4) if len(findings) > 4 else "")
        stale_lines.append("  - `%s`: %s" % (entry.id, paths))
    if stale_lines:
        more = ["  - and %d more: `nsit list` shows every entry" % (len(stale_lines) - MOST_STALE)] if len(stale_lines) > MOST_STALE else []
        notes.append("\n".join([STALE] + stale_lines[:MOST_STALE] + more))
    for name in sorted(set(name for name, _finding in gone)):
        paths = [finding.text() for source, finding in gone if source == name]
        listed = ", ".join(paths[:8]) + (" and %d more" % (len(paths) - 8) if len(paths) > 8 else "")
        notes.append(CLAUDE_MD_GONE % (name, listed))
    if untidy:
        more = ["  - and %d more: `nsit tidy` lists them all" % (len(untidy) - MOST_UNTIDY)] if len(untidy) > MOST_UNTIDY else []
        notes.append("\n".join([UNTIDY] + ["  - " + text for text in untidy[:MOST_UNTIDY]] + more))
    if idle:
        notes.append(IDLE % (idle, "entry has" if idle == 1 else "entries have"))
    done = _counted(
        ['- "%s" Ended because %s. (%s, %s; id: %s)' % (item.entry.rule, item.reason, item.entry.who, item.entry.when, item.entry.id) for item in ended if not item.problem]
    )
    tail = ("\n\n" + ENDED + "\n" + "\n".join(done) if done else "")
    tail += ("\n\n## Needs attention\n" + "\n".join(notes) if notes else "") + "\n\n" + KEEPING
    if not entries:
        return HEADER + "\n\n" + EMPTY + tail
    marked = set(entry.id for entry, _findings in outdated)
    everywhere = _first([entry for entry in entries if not entry.scoped])
    scoped = _first([entry for entry in entries if entry.scoped])
    head = HEADER + "\n\n" + INTRO % (len(entries), "entry" if len(entries) == 1 else "entries")
    room = budget - len(head) - len(tail)

    def text_of(entry: Entry, form) -> str:
        return "\n" + form(entry) + (STALE_MARK if entry.id in marked else "")

    def build(first_form, second_form, most: int) -> Tuple[str, int, int]:
        """The two sections in these forms, as far as `most` characters go. Returns (text, entries for everywhere shown, scoped shown)."""
        body, counts = "", []
        for title, group, form in (("## Everywhere", everywhere, first_form), ("## Only where stated\n" + SCOPED, scoped, second_form)):
            section, count = "", 0
            for entry in group:
                text = text_of(entry, form)
                if len(body) + len(section) + len(text) + len(title) + 2 > most:
                    break
                section += text
                count += 1
            if section:
                body += "\n\n" + title + section
            counts.append(count)
        return body, counts[0], counts[1]

    body, shown_everywhere, shown_scoped = build(line, line, room)
    saved = ""
    if shown_everywhere + shown_scoped < len(entries):
        for first_form, second_form, said in ((line, short, SHORT_SCOPED), (short, short, SHORT_ALL)):
            saved = "\n\n" + said
            body, shown_everywhere, shown_scoped = build(first_form, second_form, room - len(saved) - len(LEFT_OUT) - 12)
            if shown_everywhere + shown_scoped == len(entries):
                break
    missing = len(entries) - shown_everywhere - shown_scoped
    left = ""
    if missing:
        unlisted = len(everywhere) - shown_everywhere
        left = "\n\n" + LEFT_OUT % (missing, "entry is" if missing == 1 else "entries are", unlisted)
    return head + saved + body + left + tail


def _pass_on_root(env: dict, root: str) -> None:
    """Tell later `nsit` calls which folder this session's store is in.

    Claude Code runs the lines of CLAUDE_ENV_FILE before each Bash command of the session, so the
    write command finds the same folder even after Claude has changed directory.
    """
    path = env.get("CLAUDE_ENV_FILE")
    if not path:
        return
    text = "export NSIT_PROJECT_DIR=%s\n" % shlex.quote(root)
    data = env.get("CLAUDE_PLUGIN_DATA")
    if isinstance(data, str) and os.path.isabs(data):  # where `nsit tidy` finds how often an entry came up
        text += "export NSIT_PLUGIN_DATA=%s\n" % shlex.quote(data)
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


def run(stdin_text: str, env: dict, out, today: Optional[str] = None) -> int:
    given = hookio.given(stdin_text)
    root = hookio.project_root(given, env)
    store = Store(root)
    entries, unreadable = store.load()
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
    ended = []  # type: List[until.Ended]
    try:  # entries whose day has passed or whose condition is met end here, before the index is made
        ended = until.end_reached(store, listed, env, today or datetime.date.today().isoformat(), known)
    except Exception:
        pass
    over = set(item.entry.id for item in ended)
    listed = [entry for entry in listed if entry.id not in over]
    outdated = []  # type: List[Tuple[Entry, List[stale.Finding]]]
    gone = []  # type: List[Tuple[str, stale.Finding]]
    try:
        outdated, gone = stale.look(listed, root, env)
    except Exception:
        pass
    untidy = []  # type: List[str]
    try:  # lines of CLAUDE.md and the like that repeat or contradict the memory
        from . import tidy

        day = today or datetime.date.today().isoformat()
        clean = [entry for entry in entries if entry.status != "active" and not secretscan.scan_all(entry.texts(), known)]
        files = instructions.Files(root)
        for item in ended:  # what the plugin ended just now: any line on its subject may still say it
            if not item.problem:
                untidy += [
                    "`%s` is on the subject of entry `%s`, which ended just now: \"%s\"" % (found.line.place, item.entry.id, found.line.quoted())
                    for found in instructions.for_entry(files, item.entry)
                ]
        spoken = set(text.split("`")[1] for text in untidy)
        untidy += [note.text for note in tidy.look(files, listed + clean, day) if note.kind != "alike" and note.text.split("`")[1] not in spoken]
    except Exception:
        pass
    idle = 0
    try:  # scoped entries that have not come up for a long time
        from . import usage

        day = today or datetime.date.today().isoformat()
        usage.begin(env, root, day)
        idle = len(usage.idle(usage.read(env, root), listed, day))
    except Exception:
        pass
    text = render(listed, unreadable, withheld, ended=ended, outdated=outdated, gone=gone, untidy=untidy, idle=idle)
    out.write(text + "\n")
    _pass_on_root(env, root)
    _start_again(given, env)
    try:  # which entries this session has in front of it from the start: recall.py does not hold a command back for those
        shown.Shown(env, given.get("session_id"), kind="index").put([entry.id for entry in listed if "id: %s)" % entry.id in text])
    except Exception:
        pass
    return 0
