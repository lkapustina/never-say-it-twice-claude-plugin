"""nsit: the one command that writes the project memory.

    nsit add        keep a new entry
    nsit update     change an entry that is still right in substance
    nsit supersede  replace an entry with a new one
    nsit retire     end an entry
    nsit unblock    lift the block of an entry
    nsit allow      let a blocked action through for the rest of this turn
    nsit list       show the entries
    nsit show       print one entry file
    nsit tidy       show what the memory and the project's instruction files say twice or two ways

Every write checks the entry, refuses secrets and duplicates, and then writes one file.

Inside a Claude Code session the plugin's PreToolUse hook (guard.py) lets `unblock` and `allow`,
and a change to an entry that has a block, through only in a turn in which the person's message
asked for it. In the person's own terminal nothing stands in the way.
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
from typing import List, Optional, Sequence, Tuple

from . import dedupe, gitlocal, instructions, secretscan, stale, tidy, until, usage
from .scope import command_matches, commands_in, path_matches, path_parts, path_regex, static_prefix
from .store import ID_RE, Entry, Store, clean, find_root, is_date, parse_check, slug, validate

OK, FAILED, USAGE, DUPLICATE, SECRET, MISSING = 0, 1, 2, 3, 4, 5
NOBODY = "nobody: learned from a failed command"  # who decided a lesson that nobody decided

EPILOG = """\
exit codes: 0 saved, 2 the command or the entry is not right, 3 refused as a duplicate,
            4 refused because it holds a secret, 5 no such entry (or it has ended)

examples:
  nsit add --rule 'Run the tests with pnpm test, never npm test.' \\
           --why 'The lockfile is pnpm'\\''s and npm rewrites it.' --command 'npm test'
  nsit add --rule 'Leave the pricing page alone.' --why 'The redesign will replace it.' \\
           --path 'src/pages/pricing/**' --until-branch redesign
  nsit add --rule 'No deploys.' --why 'The audit is running.' --command 'npm run deploy' --until 2026-12-11
  nsit add --rule 'Run pnpm test, never npm test.' --why 'npm cannot resolve the workspace packages.' \\
           --command 'npm test' --source failure
  nsit add --rule 'Never edit generated/ by hand; change the schema and run make gen.' --why 'The files are overwritten.' \\
           --breaks-path 'generated/**' --instead 'Run make gen.'
  nsit update no-push-main --breaks-command 'git push * main' --broken
  nsit supersede run-tests-pnpm-test-never-npm --rule '...' --why '...'
  nsit retire leave-pricing-page-alone --why 'The redesign branch was merged.'
  nsit unblock no-push-main --why 'Ada: the branch protection does this now.'
"""


class Stop(Exception):
    """Ends the command with a message and an exit code."""

    def __init__(self, code: int, message: str) -> None:
        Exception.__init__(self, message)
        self.code = code
        self.message = message


class Run(object):
    """What one run of the command works with."""

    def __init__(self, store: Store, env: dict, out, today: str) -> None:
        self.store = store
        self.env = env
        self.out = out
        self.today = today
        self._known = None  # type: Optional[List[secretscan.Known]]
        self._files = None  # type: Optional[instructions.Files]
        self.notes = []  # type: List[str]  # what the command put right by itself, said after the entry; "{id}" is the entry's id

    def files(self) -> instructions.Files:
        """The project's instruction files (CLAUDE.md and the like), read once."""
        if self._files is None:
            self._files = instructions.Files(self.store.root)
        return self._files

    def say(self, text: str) -> None:
        self.out.write(text + "\n")

    def known_secrets(self) -> List[secretscan.Known]:
        if self._known is None:
            self._known = secretscan.project_secrets(self.store.root, self.env)
        return self._known

    def who(self) -> str:
        """Who is at the keyboard: the git user name, else the login name."""
        name = ""
        try:
            done = subprocess.run(
                ["git", "config", "user.name"],
                cwd=self.store.root,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                universal_newlines=True,
                timeout=5,
            )
            name = done.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            pass
        return name or self.env.get("USER") or self.env.get("LOGNAME") or self.env.get("USERNAME") or "unknown"


def _content_options(parser: argparse.ArgumentParser, new: bool) -> None:
    parser.add_argument("--rule", required=new, help="the instruction, in one sentence")
    parser.add_argument("--why", required=new, help="the reason behind it")
    parser.add_argument("--who", help="who decided it (default: the git user name; with --source failure, that nobody did)")
    parser.add_argument("--when", metavar="YYYY-MM-DD", help="when it was decided (default: today)")
    parser.add_argument("--path", action="append", default=[], metavar="GLOB", help="files it applies to, like 'src/billing/**' (can repeat)")
    parser.add_argument("--command", action="append", default=[], metavar="TEXT", help="a shell command it applies to, like 'npm test' (can repeat)")
    parser.add_argument("--task", action="append", default=[], metavar="WORD", help="a kind of work it applies to, like 'release' (can repeat)")
    parser.add_argument("--everywhere", action="store_true", help="it applies to all work in the project")
    parser.add_argument("--until", metavar="DAY-OR-TEXT", help="when it ends: a day like 2026-12-11 (it holds through that day, then ends by itself), or words like 'the client signs off' ('' for no end)")
    parser.add_argument("--until-branch", metavar="NAME", help="it ends by itself when this git branch is merged into the main branch, or is gone")
    parser.add_argument("--until-tag", metavar="NAME", help="it ends by itself when this git tag exists")
    parser.add_argument("--until-path", metavar="PATH", help="it ends by itself when this file or folder exists")
    parser.add_argument("--until-gone", metavar="PATH", help="it ends by itself when this file or folder is gone")
    parser.add_argument("--breaks-command", action="append", default=[], metavar="TEXT", help="a command that breaks the rule when it runs, like 'npm install*' or 'git push * main' (can repeat)")
    parser.add_argument("--breaks-path", action="append", default=[], metavar="GLOB", help="files that break the rule when they are changed, like 'generated/**' (can repeat)")
    parser.add_argument("--instead", metavar="TEXT", help="what to do instead of the action that breaks the rule")
    parser.add_argument("--block", action="store_true", help="from now on the plugin denies the actions that break the rule")
    parser.add_argument("--broken", action="store_true", help="the rule was broken (again): count that on the entry, and turn the block on")
    parser.add_argument("--block-why", metavar="TEXT", help="why the block is on, and who asked for it")
    if not new or new == "supersede":
        parser.add_argument("--no-breaks", action="store_true", help="the entry no longer names actions that break it; its block goes with them")
    parser.add_argument("--source", help="where it came from: chat (default), correction, failure, or a file")
    parser.add_argument("--distinct-from", action="append", default=[], metavar="ID", help="an entry that looks alike but is a different rule (can repeat)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nsit",
        description="Writes the project memory in .never-say-it-twice/entries/, one file per entry.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument("--root", metavar="DIR", help="the project folder (default: found from where Claude was started)")
    actions = parser.add_subparsers(dest="action", metavar="<action>")
    actions.required = True

    def action(name: str, text: str) -> argparse.ArgumentParser:
        return actions.add_parser(name, help=text, description=text, allow_abbrev=False)

    add = action("add", "keep a new entry")
    _content_options(add, new=True)
    add.add_argument("--id", help="the entry's id (default: made from the rule)")

    update = action("update", "change an entry that is still right in substance: its wording, reason, scope or end")
    update.add_argument("id")
    _content_options(update, new=False)

    supersede = action("supersede", "replace an entry with a new rule; scope, end and what breaks it carry over unless given")
    supersede.add_argument("id")
    _content_options(supersede, new="supersede")

    retire = action("retire", "end an entry that no longer applies")
    retire.add_argument("id")
    retire.add_argument("--why", required=True, help="why it ended")

    unblock = action("unblock", "lift the block of an entry: its actions are held back once per session again, no longer denied")
    unblock.add_argument("id")
    unblock.add_argument("--why", required=True, help="who asked for it and why")

    allow = action("allow", "let the blocked action of an entry through for the rest of this turn; the block stays on")
    allow.add_argument("id")
    allow.add_argument("--why", required=True, help="who asked for it and why")

    listing = action("list", "show the active entries")
    listing.add_argument("--all", action="store_true", help="also show superseded and retired entries")

    show = action("show", "print one entry file")
    show.add_argument("id")

    action("tidy", "show what the memory and the project's instruction files say twice or two ways; changes nothing")
    return parser


def _unique(items: Sequence[str]) -> List[str]:
    kept = []  # type: List[str]
    for item in items:
        item = clean(item)
        if item and item not in kept:
            kept.append(item)
    return kept


def _scope(args: argparse.Namespace) -> Optional[Tuple[List[str], List[str], List[str]]]:
    """The scope the command line asks for, or None when it says nothing about scope."""
    paths, commands, tasks = _unique(args.path), _unique(args.command), _unique(args.task)
    if args.everywhere and (paths or commands or tasks):
        raise Stop(USAGE, "--everywhere cannot go together with --path, --command or --task")
    if args.everywhere or paths or commands or tasks:
        return paths, commands, tasks
    return None


BROKEN_AGAIN = "The person said the rule was broken again."
ASKED_FOR = "Turned on with --block, without a counted breach."


def _breaks(args: argparse.Namespace) -> Optional[Tuple[List[str], List[str]]]:
    """The actions that break the entry, as (commands, paths). None when the command line names none."""
    commands, paths = _unique(args.breaks_command), _unique(args.breaks_path)
    for command in commands:
        if command.split()[:1] in ([], ["*"]):
            raise Stop(USAGE, "--breaks-command must start with the program's name, like 'npm install*' or 'git push * main'")
    for path in paths:
        if path_regex(path) is None:
            raise Stop(USAGE, "--breaks-path '%s' is not a path or a glob like 'generated/**'" % path)
    return (commands, paths) if commands or paths else None


def _apply_breaks(args: argparse.Namespace, run: Run, entry: Entry) -> bool:
    """Put what the command line says about breaking actions and the block on the entry. True when something changed."""
    changed = False
    breaks = _breaks(args)
    if getattr(args, "no_breaks", False):
        if breaks or args.block or args.broken:
            raise Stop(USAGE, "--no-breaks cannot go together with --breaks-command, --breaks-path, --block or --broken")
        entry.breaks_commands, entry.breaks_paths = [], []
        entry.block = entry.block_since = entry.block_why = ""
        changed = True
    elif breaks:
        entry.breaks_commands, entry.breaks_paths = breaks
        changed = True
    if args.instead is not None:
        entry.instead = clean(args.instead)
        changed = True
    if args.block_why is not None and not (args.block or args.broken or entry.block == "on"):
        raise Stop(USAGE, "--block-why goes with --block or --broken, or with an entry whose block is on")
    if args.block or args.broken:
        if not entry.guarded:
            raise Stop(USAGE, "a block needs the action that breaks the rule: add --breaks-command '...' or --breaks-path '...'")
        if entry.block != "on":
            entry.block_since = run.today
        entry.block = "on"
        entry.block_why = BROKEN_AGAIN if args.broken else ASKED_FOR
        if args.broken:  # counted only when it was broken: a block the person just asks for is no breach
            entry.broken, entry.broken_last = str(entry.times_broken + 1), run.today
        changed = True
    if args.block_why is not None:
        entry.block_why = clean(args.block_why)[:200]
        changed = True
    return changed


_MERGED = re.compile(r"(?i)(?<![A-Za-z])merg(?:e|ed|es|ing)(?![A-Za-z])")
_SAYS_BRANCH = re.compile(r"(?i)(?<![A-Za-z])branch(?![A-Za-z])")
_A_REF_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
_NO_BRANCH_NAME = frozenset(
    "the a an branch branches is are was were has have had been be being gets get got into onto to in on of until till when once after as soon "
    "and or it its merged merge merges merging gone deleted pr pull request back done finished completed fully finally".split()
)
MOST_NAMES = 12


def _branch_in_words(text: str, run: Run) -> str:
    """The check for an end given in words that name a branch of this repository and say it is merged
    ("the redesign branch is merged"). "" when the words are not that, or the check cannot be made here.

    A name that is a plain word ("redesign") counts when the words also say "branch"; one that
    can hardly be anything else ("feature/checkout", "redesign-2") counts on its own. Two
    branches named: nothing is added, the words stay words.
    """
    if not _MERGED.search(text):
        return ""
    root, env = run.store.root, run.env
    mains = None  # type: Optional[List[str]]
    named, plain = [], []  # type: Tuple[List[str], List[str]]
    seen = set()
    for word in _A_REF_NAME.findall(text):
        word = word.rstrip("./-")
        if len(word) < 2 or word.lower() in _NO_BRANCH_NAME or word in seen or parse_check("branch " + word) is None:
            continue
        seen.add(word)
        if len(seen) > MOST_NAMES:
            break
        refs = gitlocal.branch_refs(root, env, word)
        if not refs:
            continue
        if mains is None:
            mains = gitlocal.main_refs(root, env)
        if any(ref in mains for ref in refs):
            continue  # the branch things are merged into
        (plain if re.match(r"^[a-z]+$", word) and not _SAYS_BRANCH.search(text) else named).append(word)
    if len(named) != 1:
        if not named and len(plain) == 1:
            run.notes.append(
                "  note: there is a branch '%s' here. If --until means that branch, name it, and the plugin ends the entry by "
                "itself when it is merged: nsit update {id} --until-branch %s" % (plain[0], plain[0])
            )
        return ""
    name = named[0]
    met, found = until.check_met(("branch", name, ""), root, env)
    if met is None:
        return ""
    if met:
        run.notes.append("  note: --until names the branch '%s', but %s already, so the plugin cannot watch for that; the end stays in words" % (name, found))
        return ""
    commit = gitlocal.commit_of(root, env, name)
    run.notes.append(
        "  --until names the branch '%s', which is in this repository: the check was added for you, the same as "
        "--until-branch %s. The words are kept as you gave them." % (name, name)
    )
    return "branch %s%s" % (name, " @" + commit if commit else "")


def _end(args: argparse.Namespace, run: Run) -> Optional[Tuple[str, str]]:
    """The end the command line asks for, as (until, until_check). None when it says nothing about the end."""
    checks = [(kind, getattr(args, "until_" + kind)) for kind in ("branch", "tag", "path", "gone") if getattr(args, "until_" + kind) is not None]
    if args.until is None and not checks:
        return None
    if len(checks) > 1:
        raise Stop(USAGE, "give one of --until-branch, --until-tag, --until-path and --until-gone, not several")
    text = clean(args.until or "")
    day = until.day_of(text)
    if day:
        text = day
        if day < run.today:
            raise Stop(
                USAGE,
                "--until %s: that day (a %s) has already passed; today is %s %s. Give the day the entry holds through."
                % (day, until.weekday(day), until.weekday(run.today), run.today),
            )
    if not checks:
        return text, (_branch_in_words(text, run) if text and not day else "")
    kind, value = checks[0]
    check = "%s %s" % (kind, clean(value))
    parsed = parse_check(check)
    if parsed is None:
        what = "a branch name" if kind == "branch" else "a tag name" if kind == "tag" else "a path inside the project, counted from its top"
        raise Stop(USAGE, "--until-%s must be %s" % (kind, what))
    met, found = until.check_met(parsed, run.store.root, run.env)
    in_words = " Say the end in words with --until instead, or give the right name."
    if met is None:
        raise Stop(USAGE, "--until-%s cannot be checked here: %s.%s" % (kind, found, in_words))
    if met and kind == "branch" and "gone" in found:
        raise Stop(USAGE, "--until-branch: there is no branch '%s' in this repository (`git branch -a` lists them).%s" % (parsed[1], in_words))
    if met:
        raise Stop(USAGE, "--until-%s: %s already, so the entry would end at once.%s" % (kind, found, in_words))
    if kind == "branch":
        commit = gitlocal.commit_of(run.store.root, run.env, parsed[1])
        check = "branch %s%s" % (parsed[1], " @" + commit if commit else "")
    else:
        check = "%s %s" % (kind, parsed[1])
    return text or until.in_words(kind, parsed[1]), check


def _to_come(run: Run, paths: Sequence[str], old_paths: Sequence[str] = (), old_to_come: Sequence[str] = ()) -> List[str]:
    """Those of `paths` that match no file yet. A path the entry already had, and that had files, is not one: it is stale."""
    try:
        dead = stale.unmatched(paths, run.store.root)
    except Exception:
        return []
    return [path for path in dead if path not in old_paths or path in old_to_come]


def _when(args: argparse.Namespace, run: Run) -> str:
    if args.when is None:
        return run.today
    if not is_date(args.when):
        raise Stop(USAGE, "--when must be a date like 2026-12-06")
    return args.when


def _active(run: Run, entry_id: str) -> Tuple[Entry, List[Entry]]:
    entries = run.store.load()[0]
    for entry in entries:
        if entry.id == entry_id:
            if entry.status != "active":
                raise Stop(MISSING, "'%s' is %s; it cannot be changed. Add a new entry instead." % (entry_id, entry.status))
            return entry, entries
    raise Stop(MISSING, "there is no entry '%s'. `nsit list` shows the entries." % entry_id)


def _check(run: Run, entry: Entry) -> None:
    """Refuse an entry that is not well-formed or that holds a secret."""
    problems = validate(entry)
    if problems:
        raise Stop(USAGE, "not saved: " + "; ".join(problems) + ".")
    kinds = secretscan.scan_all(entry.texts(), run.known_secrets())
    if kinds:
        raise Stop(
            SECRET,
            "not saved: the text looks like it holds a secret (%s).\n"
            "The memory never keeps secret values. Say where the value lives instead, for example\n"
            "\"the token is STRIPE_KEY in .env\", and run the command again.\n"
            "If nothing in it is a secret, word that part another way." % "; ".join(kinds),
        )


def _check_new_rule(entry: Entry, entries: List[Entry], distinct: Sequence[str], skip: Sequence[str]) -> None:
    """Refuse a rule the memory already has, or one that looks like an entry it has."""
    unknown = [entry_id for entry_id in distinct if entry_id not in [item.id for item in entries]]
    if unknown:
        raise Stop(MISSING, "--distinct-from names no entry: " + ", ".join(unknown))
    active = [item for item in entries if item.status == "active" and item.id not in skip]
    same = [item for item in active if dedupe.same(item.rule, entry.rule)]
    alike = [item for item in active if item not in same and item.id not in distinct and dedupe.alike(item.rule, entry.rule)]
    if not same and not alike:
        return
    first = (same + alike)[0].id
    lines = ["not saved: the memory already has %s." % ("this rule" if same else "an entry that looks like this one")]
    lines += ['  %s: "%s" (%s)' % (item.id, item.rule, item.scope_text()) for item in same + alike]
    lines.append("The same rule, said better or for more places: nsit update %s ..." % first)
    lines.append("A new rule that replaces it: nsit supersede %s --rule ... --why ..." % first)
    if not same:
        lines.append("A different rule after all: run the command again with --distinct-from %s" % " --distinct-from ".join(item.id for item in alike))
    raise Stop(DUPLICATE, "\n".join(lines))


def _describe(run: Run, entry: Entry, entries: List[Entry], skip: Sequence[str] = ()) -> None:
    run.say("  %s, %s; applies: %s%s" % (entry.who, entry.when, entry.scope_text(), "; until: " + entry.until if entry.until else ""))
    day, check = until.day_of(entry.until), parse_check(entry.until_check)
    if day:
        run.say("  it holds through %s %s; the plugin ends it by itself after that day" % (until.weekday(day), day))
    elif until.day_inside(entry.until):
        inside = until.day_inside(entry.until)
        run.say("  note: the day %s stands among other words, so the plugin will not end the entry by itself. For that, pass the day alone: nsit update %s --until %s" % (inside, entry.id, inside))
    if check:
        run.say("  the plugin ends it by itself when %s" % until.in_words(check[0], check[1]))
    for note in run.notes:
        run.say(note.replace("{id}", entry.id))
    del run.notes[:]
    if entry.blocked:
        run.say("  blocked: the plugin denies %s from now on, in every session; only the person can lift that" % entry.breaks_text())
    elif entry.guarded and entry.block == "off":
        run.say("  breaks it: %s; its block was lifted, so that is held back once per session as a reminder and not denied" % entry.breaks_text())
    elif entry.guarded:
        run.say("  breaks it: %s; that is held back once per session, and blocked from the first time it is done anyway" % entry.breaks_text())
    for path in entry.paths_to_come:
        run.say("  note: no file matches '%s' yet; the entry applies once one does. If the path is a slip, give the right one: nsit update %s --path '...'" % (path, entry.id))
    near = [
        item
        for item in entries
        if item.status == "active" and item.id != entry.id and item.id not in skip and dedupe.related(item.rule, entry.rule)
    ]
    if near:
        run.say("on the same subject; check that they still hold together:")
        for item in near[:3]:
            run.say('  %s: "%s"' % (item.id, item.rule))


MOST_LINES = 6
ON_SUBJECT = (
    "on the same subject in the project's instruction files:\n%s\n"
    "The project must not say one thing twice, or two different things. Read these lines. One that this entry replaces "
    "or contradicts is outdated: remove it with the Edit tool, or cut it down to what still holds. One that says the "
    "same as this entry: remove it too, the entry says it now. One about something else: leave it. Tell the person in "
    "one line what you changed."
)
ON_ENDED_SUBJECT = (
    "lines of the project's instruction files on the subject of the entry that ended:\n%s\n"
    "One that still says what the ended entry said is outdated: remove or replace it with the Edit tool, and tell the "
    "person in one line. One about something else: leave it."
)
NONE_FOUND = (
    "no line of the project's instruction files (%s) matched this entry by its words. If you know of a line there that "
    "this entry replaces, contradicts or repeats, remove it with the Edit tool and tell the person in one line."
)
REPEATS = (
    "not saved: %s already says this:\n  %s\n"
    "An entry that only repeats an instruction file is not kept: that file is read at the start of every session.\n"
    "If the entry adds something the line does not say (the reason, an end, where it applies, what breaks it), give "
    "that and run the command again. If the line is outdated and the entry replaces it, word the rule as it holds now."
)
_NO_REASON = frozenset(("", "not stated", "none", "unknown", "no reason given", "n a", "not given"))


def _lines_text(found: Sequence[instructions.Found]) -> str:
    lines = ["  %s: %s" % (item.line.place, item.line.quoted(160)) for item in found[:MOST_LINES]]
    if len(found) > MOST_LINES:
        lines.append("  and %d more: `nsit tidy` shows what repeats" % (len(found) - MOST_LINES))
    return "\n".join(lines)


def _on_subject(run: Run, entries: Sequence[Entry]) -> List[instructions.Found]:
    """The lines of the instruction files on the subject of these entries, each line once. Empty when anything goes wrong."""
    found = []  # type: List[instructions.Found]
    try:
        for entry in entries:
            found += [item for item in instructions.for_entry(run.files(), entry) if item.line.place not in [other.line.place for other in found]]
    except Exception:
        return []
    return found


def _adds_nothing(entry: Entry, line: instructions.Line) -> bool:
    """Whether an entry says no more than a line of an instruction file does: no reason of its own, no scope, no end, no block."""
    if entry.scoped or entry.until or entry.until_check or entry.guarded or entry.instead:
        return False
    if dedupe.normalized(entry.why) in _NO_REASON:
        return True
    own = dedupe.tokens(entry.why) - line.words - dedupe.tokens(entry.rule) - instructions.COMMON
    return len(own) < 2


def _say_lines(run: Run, entries: Sequence[Entry]) -> None:
    """After a new rule is saved: the lines of the instruction files on its subject, or one line that none was found."""
    found = _on_subject(run, entries)
    if found:
        run.say(ON_SUBJECT % _lines_text(found))
        return
    try:
        names = [name for name, _count in run.files().sizes]
    except Exception:
        names = []
    if names:
        run.say(NONE_FOUND % ", ".join(names))


def _check_repeats(run: Run, entry: Entry) -> None:
    """Refuse an entry that only repeats what an instruction file already says."""
    for item in _on_subject(run, [entry]):
        if item.near == "same" and _adds_nothing(entry, item.line):
            raise Stop(DUPLICATE, REPEATS % (item.line.place, item.line.quoted(160)))


# Words for the person at the keyboard: they name nobody, and the next reader cannot tell who that was.
_AT_THE_KEYBOARD = frozenset("user me i myself owner developer dev person human author you operator programmer engineer requester".split())
_SAYS_NO_MORE = frozenset(
    "the a an this that my our current present project repo repository codebase code at keyboard of in here request requested and with plus".split()
)
# A `--who` that says nothing at all: "not stated", "unknown", "n/a".
_SAYS_NOTHING = frozenset(
    """
    unknown unspecified unstated unnamed unclear anonymous none nobody na tbd someone somebody anyone
    not-stated not-specified not-given not-known not-mentioned not-said not-sure not-clear not-applicable not-available
    n-a no-one no-name nobody-in-particular
    """.split()
)
_AN_INITIAL = re.compile(r"^[A-Za-z]\.$")
# Next to a name, a whole part of the value that is nothing but such a word, and one that cannot be the
# other person's role: "Marta, with the user", "Marta and me", "Marta & I". "Marta, developer" stays.
_PARTS = re.compile(r"(\s*[,;]\s*|\s+[&+]\s+|\s+and\s+|\s+with\s+|\s+plus\s+)")
_LEADS_IN = re.compile(r"^(?:together\s+with|with|and|plus)\s+", re.IGNORECASE)
_ONLY_THE_USER = re.compile(r"(?:(?:[Tt]he|[Tt]his)\s+)?(?:current\s+)?[Uu]ser|[Mm]e|[Mm]yself|I|[Tt]he\s+(?:human|requester|person\s+at\s+the\s+keyboard)")


def is_no_name(who: str) -> bool:
    """Whether `--who` is only a word for the person at the keyboard: "the user", "me", "project owner", "the developer"."""
    if _AN_INITIAL.match(who.strip()):
        return False
    words = [word for word in re.findall(r"[a-z]+", who.lower()) if word not in _SAYS_NO_MORE]
    return bool(words) and all(word in _AT_THE_KEYBOARD for word in words)


def says_nothing(who: str) -> bool:
    """Whether `--who` names nobody at all: "not stated", "unknown", "unspecified", "n/a", "none"."""
    return "-".join(re.findall(r"[a-z]+", who.lower())) in _SAYS_NOTHING


def _with_the_name(who: str, name: str) -> str:
    """`who` with the person's name in place of each whole part that is nothing but a word for them."""
    parts = _PARTS.split(who)
    for place in range(0, len(parts), 2):
        part = parts[place]
        lead = _LEADS_IN.match(part.lstrip())
        core = part.strip()[lead.end():] if lead else part.strip()
        if _ONLY_THE_USER.fullmatch(core.strip()):
            before = part[: len(part) - len(part.lstrip())] + (lead.group(0) if lead else "")
            parts[place] = before + name + part[len(part.rstrip()):]
    return "".join(parts)


def _who(args: argparse.Namespace, run: Run, source: Optional[str] = None) -> str:
    """Who decided it. A lesson from a failure was decided by nobody, unless the command line names someone.

    A word for the person at the keyboard ("the user"), or one that says nothing ("not stated"), is no
    name: the default is used in its place, and said. Next to a name, only a whole part of the value
    that is nothing but such a word is replaced ("Marta, with the user"); all else stays as given.
    """
    given = clean(args.who or "")
    nothing = says_nothing(given)
    if given and not nothing and not is_no_name(given):
        named = _with_the_name(given, clean(run.who()))
        if named != given:
            run.notes.append(
                "  note: in --who '%s' the words for the person at the keyboard name nobody, so the entry says the name it "
                "uses without --who in their place: %s" % (given, named)
            )
        return named
    lesson = clean(source if source is not None else (args.source or "")).lower() == "failure"
    who = NOBODY if lesson else clean(run.who())
    if given:
        run.notes.append(
            "  note: --who '%s' %s, so the entry says what it says without --who: %s. When someone else decided it, give "
            "that name with --who." % (given, "names nobody" if nothing else "is a word for the person at the keyboard and no name", who)
        )
    return who


_IN_BACKTICKS = re.compile(r"`([^`\n]{1,80})`")
_PROGRAMS = frozenset(
    """
    make just task npm npx pnpm yarn bun node deno pip pip3 poetry uv pipenv pdm conda python python3 pytest tox nox ruff mypy
    black flake8 cargo go gradle gradlew mvn mvnw docker docker-compose podman git rake bundle php composer dotnet
    terraform kubectl helm jest vitest mocha eslint tsc sh bash
    """.split()
)


def _commands_named(rule: str) -> List[str]:
    """The commands a rule names in backticks, each as its first words: "Run `make setup` before `make test`" gives both."""
    found = []  # type: List[str]
    for text in _IN_BACKTICKS.findall(rule):
        for words in commands_in(text):
            name = os.path.basename(words[0])
            plain = re.match(r"^[a-z][a-z0-9_-]*$", name) is not None
            if not (name in _PROGRAMS or words[0].startswith("./") or (plain and len(words) > 1 and "." not in words[1])):
                continue  # `.cache`, `unittest`, `settings.json`: not a command line
            first = words[:1]
            for word in words[1:3]:
                if not re.match(r"^[A-Za-z0-9][\w:./-]*$|^-m$", word):
                    break
                first.append(word)
            first = " ".join(first[:2] if first[1:2] != ["-m"] else first[:3])
            if first not in found:
                found.append(first)
    return found


def _say_commands_left_out(run: Run, entry: Entry) -> None:
    """For a lesson from a failed command: name the commands its rule speaks of and the entry does not come up for."""
    if clean(entry.source).lower() != "failure" or not entry.scoped:
        return
    left_out = [named for named in _commands_named(entry.rule) if not command_matches_any(entry.commands, named)]
    if not left_out:
        return
    scope_flags = ["--path '%s'" % path for path in entry.paths] + ["--command '%s'" % command for command in entry.commands]
    scope_flags += ["--command '%s'" % named for named in left_out] + ["--task '%s'" % task for task in entry.tasks]
    run.say(
        "  note: the rule names %s, and the entry comes up only for: %s. A session that runs %s without that will not be "
        "given it again. If the lesson is about %s too, add: nsit update %s %s"
        % (
            " and ".join("`%s`" % named for named in left_out),
            entry.scope_text(),
            "it" if len(left_out) == 1 else "one of them",
            "it" if len(left_out) == 1 else "them",
            entry.id,
            " ".join(scope_flags),
        )
    )


def command_matches_any(patterns: Sequence[str], command: str) -> bool:
    words = [command.split()]
    return any(command_matches(pattern, words) for pattern in patterns)


def _add(args: argparse.Namespace, run: Run) -> int:
    scope = _scope(args)
    if scope is None:
        breaks = _breaks(args)
        if breaks is None:
            raise Stop(USAGE, "say where it applies: --path, --command or --task (each can repeat), or --everywhere")
        scope = (list(breaks[1]), list(breaks[0]), [])  # it applies, at the least, where it can be broken
    end = _end(args, run) or ("", "")
    entry = Entry(
        rule=clean(args.rule),
        why=clean(args.why),
        who=_who(args, run),
        when=_when(args, run),
        paths=scope[0],
        commands=scope[1],
        tasks=scope[2],
        paths_to_come=_to_come(run, scope[0]),
        until=end[0],
        until_check=end[1],
        source=clean(args.source or "chat"),
    )
    _apply_breaks(args, run, entry)
    entries = run.store.load()[0]
    if args.id:
        if not ID_RE.match(args.id):  # an id is a file name inside the store, never a path
            raise Stop(USAGE, "--id must be lower-case letters, digits and dashes, at most 63 characters")
        if os.path.exists(run.store.path(args.id)):
            raise Stop(USAGE, "there is already an entry '%s'" % args.id)
        entry.id = args.id
    else:
        entry.id = run.store.free_id(slug(entry.rule))
    _check(run, entry)
    _check_new_rule(entry, entries, args.distinct_from, skip=())
    _check_repeats(run, entry)
    run.store.save(entry)
    run.say("saved %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    _describe(run, entry, entries)
    _say_commands_left_out(run, entry)
    _say_lines(run, [entry])
    return OK


def _still_named(entry: Entry, left: Sequence[str]) -> List[str]:
    """Folders or files of paths the entry no longer has, which its rule, reason or "instead" still name."""
    found = []  # type: List[str]
    text = " ".join((entry.rule, entry.why, entry.instead))
    for path in left:
        _text, anchored, parts = path_parts(path)
        plain = static_prefix("/".join(parts)).strip("/")
        if not plain or (not anchored and len(plain) < 4):
            continue
        if path_matches(entry.paths, plain) or any(static_prefix("/".join(path_parts(kept)[2])).startswith(plain + "/") for kept in entry.paths):
            continue  # the old place is still covered, or a path below it is: the words still fit
        if re.search(r"(?<![\w./-])%s(?![\w-])" % re.escape(plain), text) and plain not in found:
            found.append(plain)
    return found


_NUMBER_WORDS = dict(zip("zero one two three four five six seven eight nine ten eleven twelve".split(), range(13)))
_A_VALUE = re.compile(
    r"(?i)(?<![\w./-])(?:\d+(?:[.,:]\d+)*%?|v\d+(?:\.\d+)*|" + "|".join(_NUMBER_WORDS) + r"|"
    r"mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?|"
    r"january|february|march|april|june|july|august|september|october|november|december)(?![\w/-])"
)


def _values(text: str) -> List[str]:
    """The numbers, versions, weekdays and months a rule names: what a decision turns on."""
    found = []  # type: List[str]
    for word in _A_VALUE.findall(text):
        word = word.lower()
        word = str(_NUMBER_WORDS[word]) if word in _NUMBER_WORDS else word[:-1] if word.endswith("days") else word
        if word not in found:
            found.append(word)
    return sorted(found)


def says_something_else(old: str, new: str, new_why: bool) -> str:
    """Why a new wording is another rule and not the old one in better words. "" when it is the old one.

    Plain signs, no model: a number, a version, a weekday or a month that changed; the same
    words with a "not" added or taken away; hardly a word in common; or a new reason together
    with a wording that is not close to the old one. A place that was renamed ("src/api/"
    to "src/http/") leaves the rest of the words as they were, and goes through.
    """
    if dedupe.same(old, new):
        return ""
    before, after = _values(old), _values(new)
    if before and after and before != after:
        return "it said %s and now says %s" % (", ".join(before), ", ".join(after))
    one, two = dedupe.tokens(old), dedupe.tokens(new)
    if one == two and instructions.said_no_to(old) != instructions.said_no_to(new):
        return "the same words, with a \"not\" added or taken away"
    if not dedupe.related(old, new):
        return "it has hardly a word in common with the old rule"
    if new_why and not dedupe.alike(old, new):
        return "a new reason comes with it, and the wording is not close to the old one"
    return ""


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


ANOTHER_RULE = (
    "not changed: the new --rule says something else than the entry does (%s).\n"
    "  the entry: \"%s\"\n"
    "`nsit update` is for the same rule in better words, with another reason or another scope: it keeps who decided it "
    "and when. A decision that changed is a new entry that replaces the old one, and the old one stays on record:\n"
    "  %s\n"
    "Give --who when someone other than the person you are talking to decided the change."
)


def _refuse_another_rule(args: argparse.Namespace, entry_id: str, old_rule: str, old_why: str) -> None:
    """Stop an update whose --rule is a new decision, before anything is written, and name the command for that."""
    if args.rule is None:
        return
    new_why = args.why is not None and not dedupe.same(clean(args.why), old_why)
    reason = says_something_else(old_rule, clean(args.rule), new_why)
    if not reason:
        return
    line = ["nsit supersede %s --rule %s --why %s" % (entry_id, _quoted(clean(args.rule)), _quoted(clean(args.why)) if args.why else "'<why it changed>'")]
    if args.who:
        line.append("--who %s" % _quoted(clean(args.who)))
    for flag, values in (("--path", args.path), ("--command", args.command), ("--task", args.task)):
        line.extend("%s %s" % (flag, _quoted(value)) for value in values or [])
    if args.until:
        line.append("--until %s" % _quoted(clean(args.until)))
    raise Stop(USAGE, ANOTHER_RULE % (reason, old_rule, " ".join(line)))


def _update(args: argparse.Namespace, run: Run) -> int:
    entry, entries = _active(run, args.id)
    old_rule, old_why = entry.rule, entry.why
    changed = False
    for name in ("rule", "why", "source"):
        value = getattr(args, name)
        if value is not None:
            setattr(entry, name, clean(value))
            changed = True
    if args.who is not None:
        entry.who = _who(args, run, source=entry.source)
        changed = True
    end = _end(args, run)
    if end is not None:  # a new end replaces the old one, words and check together
        entry.until, entry.until_check = end
        changed = True
    if args.when is not None:
        entry.when = _when(args, run)
        changed = True
    scope = _scope(args)
    left = []  # type: List[str]  # paths the entry had and has no more
    if scope is not None:
        left = [path for path in entry.paths if path not in scope[0]]
        entry.paths_to_come = _to_come(run, scope[0], entry.paths, entry.paths_to_come)
        entry.paths, entry.commands, entry.tasks = scope
        changed = True
    changed = _apply_breaks(args, run, entry) or changed
    if not changed:
        raise Stop(USAGE, "nothing to change: give at least one of --rule, --why, --who, --when, --until, --source, a scope, or what breaks it")
    if args.source is not None and args.who is None and clean(args.source).lower() == "failure" and entry.who == clean(run.who()):
        entry.who = NOBODY  # it was a lesson all along: nobody decided it
    entry.updated = run.today
    _check(run, entry)
    if not dedupe.same(old_rule, entry.rule):
        _check_new_rule(entry, entries, args.distinct_from, skip=(entry.id,))
    _refuse_another_rule(args, entry.id, old_rule, old_why)  # nothing has been written yet
    run.store.save(entry)
    run.say("updated %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    _describe(run, entry, entries)
    for place in _still_named(entry, left):
        run.say(
            "  note: the entry's words still name `%s`, which is no longer among its paths. If they are outdated, put them right: "
            "nsit update %s --rule '...'" % (place, entry.id)
        )
    found = _on_subject(run, [entry])
    if found:
        run.say(ON_SUBJECT % _lines_text(found))
    return OK


def _supersede(args: argparse.Namespace, run: Run) -> int:
    old, entries = _active(run, args.id)
    scope = _scope(args) or (list(old.paths), list(old.commands), list(old.tasks))
    end = _end(args, run) or (old.until, old.until_check)
    new = Entry(
        rule=clean(args.rule),
        why=clean(args.why),
        who=_who(args, run),
        when=_when(args, run),
        paths=scope[0],
        commands=scope[1],
        tasks=scope[2],
        paths_to_come=_to_come(run, scope[0], old.paths, old.paths_to_come),
        until=end[0],
        until_check=end[1],
        source=clean(args.source or "chat"),
        supersedes=old.id,
        breaks_commands=list(old.breaks_commands),
        breaks_paths=list(old.breaks_paths),
        instead=old.instead,
        block=old.block,
        block_since=old.block_since,
        block_why=old.block_why,
        broken=old.broken,
        broken_last=old.broken_last,
    )
    _apply_breaks(args, run, new)
    new.id = run.store.free_id(slug(new.rule))
    _check(run, new)
    if dedupe.same(old.rule, new.rule):
        raise Stop(DUPLICATE, "not saved: the new rule says the same as '%s'. To change its reason or scope: nsit update %s ..." % (old.id, old.id))
    _check_new_rule(new, entries, args.distinct_from, skip=(old.id,))
    old.status = "superseded"
    old.superseded_by = new.id
    old.ended = run.today
    _check(run, old)
    run.store.save(new)
    run.store.save(old)
    run.say("saved %s (%s)" % (new.id, run.store.relative_path(new.id)))
    run.say("  it replaces %s, which is now marked superseded" % old.id)
    _describe(run, new, entries, skip=(old.id,))
    _say_lines(run, [new, old])  # a line that still says the old rule is the one to find
    return OK


def _retire(args: argparse.Namespace, run: Run) -> int:
    entry, _entries = _active(run, args.id)
    reason = clean(args.why)
    if not reason:
        raise Stop(USAGE, "say why it ended: --why '...'")
    entry.status = "retired"
    entry.ended = run.today
    entry.ended_why = reason
    _check(run, entry)
    run.store.save(entry)
    run.say("retired %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    found = _on_subject(run, [entry])
    if found:
        run.say(ON_ENDED_SUBJECT % _lines_text(found))
    return OK


def _blocked(run: Run, entry_id: str) -> Entry:
    entry, _entries = _active(run, entry_id)
    if entry.block != "on":
        raise Stop(USAGE, "'%s' has no block: there is nothing to lift or to allow." % entry_id)
    return entry


def _reason(args: argparse.Namespace) -> str:
    reason = clean(args.why)
    if not reason:
        raise Stop(USAGE, "say who asked for it and why: --why '...'")
    return reason


def _unblock(args: argparse.Namespace, run: Run) -> int:
    entry = _blocked(run, args.id)
    entry.block, entry.block_since, entry.block_why = "off", run.today, ("Lifted: " + _reason(args))[:200]
    entry.updated = run.today
    _check(run, entry)
    run.store.save(entry)
    run.say("lifted the block of %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    if entry.guarded:
        run.say("  %s is held back once per session again, as a reminder, and no longer denied" % entry.breaks_text())
    run.say("  the rule itself still holds; `nsit update %s --block` turns the block on again" % entry.id)
    return OK


def _allow(args: argparse.Namespace, run: Run) -> int:
    entry = _blocked(run, args.id)
    _reason(args)
    run.say("allowed for the rest of this turn: %s (entry %s)" % (entry.breaks_text(), entry.id))
    run.say("  the block stays on: from the person's next message on, the action is denied again")
    if not run.env.get("CLAUDECODE"):
        run.say("  note: this has an effect only inside a Claude Code session, in a turn in which the person asked for it")
    return OK


def _list(args: argparse.Namespace, run: Run) -> int:
    entries, unreadable = run.store.load()
    shown = [entry for entry in entries if args.all or entry.status == "active"]
    if not shown:
        run.say("no entries yet" if args.all or not entries else "no active entries (nsit list --all shows the ended ones)")
    for entry in shown:
        line = "%s  [%s]  %s" % (entry.id, entry.scope_text(), entry.rule)
        if entry.until:
            line += "  (until: %s)" % entry.until
        if entry.guarded:
            line += "  (%s: %s)" % ("blocked" if entry.blocked else "breaks it", entry.breaks_text())
        if entry.status != "active":
            line += "  (%s%s%s)" % (entry.status, " by " + entry.superseded_by if entry.superseded_by else "", " " + entry.ended if entry.ended else "")
        if entry.problems:
            line += "  (to fix: %s)" % "; ".join(entry.problems)
        run.say(line)
    for name, problem in unreadable:
        run.say("! %s %s" % (name, problem))
    return OK


def _show(args: argparse.Namespace, run: Run) -> int:
    if not ID_RE.match(args.id):  # an id is a file name inside the store, never a path
        raise Stop(MISSING, "there is no entry '%s'. `nsit list --all` shows the entries." % args.id)
    try:
        with open(run.store.path(args.id), encoding="utf-8") as handle:
            run.out.write(handle.read())
    except (OSError, UnicodeDecodeError):
        raise Stop(MISSING, "there is no entry '%s'. `nsit list --all` shows the entries." % args.id)
    return OK


def _tidy(args: argparse.Namespace, run: Run) -> int:
    """Everything there is to tidy, for the person who asks to clean up the instructions. Reads only."""
    from . import session_start  # here: it is the hooks' module, and only this action needs it

    entries, unreadable = run.store.load()
    known = run.known_secrets()
    clean = [entry for entry in entries if not secretscan.scan_all(entry.texts(), known)]
    active = [entry for entry in clean if entry.status == "active"]
    files = run.files()
    if files:
        run.say("instruction files: " + ", ".join("%s (%d lines)" % pair for pair in files.sizes) + "; the budget for one is %d lines" % instructions.BUDGET_LINES)
    else:
        run.say("instruction files: none found (CLAUDE.md, .claude/CLAUDE.md, CLAUDE.local.md, CLAUDE.md in subfolders)")
    index = session_start.render(active, [], [])
    left = len(active) - index.count("\n- ")
    form = "in few words" if session_start.SHORT_ALL in index else "the scoped ones in few words" if session_start.SHORT_SCOPED in index else "in full"
    run.say(
        "memory: %d active %s, %d ended; the list at the start of a session takes %d of %d characters, with the entries %s%s"
        % (len(active), "entry" if len(active) == 1 else "entries", len(entries) - len([e for e in entries if e.status == "active"]), len(index),
           session_start.BUDGET, form, " and %d left out" % left if left > 0 else "")
    )
    notes = [note.text for note in tidy.look(files, clean, run.today, seconds=5.0, wide=True)]
    try:
        outdated, gone = stale.look(active, run.store.root, run.env)
    except Exception:
        outdated, gone = [], []
    for entry, findings in outdated:
        notes.append("entry `%s` is about paths that match no file any more: %s" % (entry.id, ", ".join(finding.text() for finding in findings[:4])))
    for name in sorted(set(name for name, _finding in gone)):
        notes.append("`%s` names paths that are gone: %s" % (name, ", ".join(finding.text() for source, finding in gone if source == name)))
    try:  # scoped entries that never come up: candidates, no more
        known_use = usage.read(run.env, run.store.root)
        for entry, count, last in usage.idle(known_use, active, run.today):
            notes.append(usage.said(entry, count, last, known_use.since) + ". A candidate to retire: propose it to the person, they decide")
    except Exception:
        pass
    for entry in entries:
        if entry.problems:
            notes.append("entry `%s` has something to fix: %s" % (entry.id, "; ".join(entry.problems)))
    notes += ["%s %s" % pair for pair in unreadable]
    notes += ["entry file %s.md looks like it holds a secret: tell the person, and do not repeat its text" % entry.id for entry in entries if entry not in clean]
    if not notes:
        run.say("nothing to tidy: no line of the instruction files repeats or contradicts an entry by its words, and no entry needs a look")
        return OK
    run.say("to look at (%d):" % len(notes))
    for note in notes:
        run.say("  " + note)
    run.say(tidy.HOW)
    return OK


ACTIONS = {
    "add": _add, "update": _update, "supersede": _supersede, "retire": _retire, "unblock": _unblock, "allow": _allow,
    "list": _list, "show": _show, "tidy": _tidy,
}


def start_folder(env: dict, cwd: str) -> str:
    """The folder Claude was started in: the SessionStart hook passes it on as NSIT_PROJECT_DIR."""
    for name in ("NSIT_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        value = env.get(name)
        if value and os.path.isdir(value):
            return value
    return cwd


def main(argv: Optional[Sequence[str]] = None, cwd: Optional[str] = None, env: Optional[dict] = None, out=None, err=None, today: Optional[str] = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    env = os.environ if env is None else env
    out = sys.stdout if out is None else out
    err = sys.stderr if err is None else err
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as stop:  # argparse has already printed the help or the error
        return stop.code if isinstance(stop.code, int) else USAGE
    root = os.path.abspath(args.root) if args.root else find_root(start_folder(env, cwd or os.getcwd()))
    run = Run(Store(root), env, out, today or datetime.date.today().isoformat())
    try:
        return ACTIONS[args.action](args, run)
    except Stop as stop:
        err.write("nsit: %s\n" % stop.message)
        return stop.code
    except Exception as error:  # never a traceback in the conversation
        err.write("nsit: something went wrong and the entry may not be saved: %s: %s\n" % (type(error).__name__, error))
        return FAILED
