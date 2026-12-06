"""nsit: the one command that writes the project memory.

    nsit add        keep a new entry
    nsit update     change an entry that is still right in substance
    nsit supersede  replace an entry with a new one
    nsit retire     end an entry
    nsit list       show the entries
    nsit show       print one entry file

Every write checks the entry, refuses secrets and duplicates, and then writes one file.
"""
import argparse
import datetime
import os
import subprocess
import sys
from typing import List, Optional, Sequence, Tuple

from . import dedupe, secretscan
from .store import ID_RE, Entry, Store, clean, find_root, is_date, slug, validate

OK, FAILED, USAGE, DUPLICATE, SECRET, MISSING = 0, 1, 2, 3, 4, 5

EPILOG = """\
exit codes: 0 saved, 2 the command or the entry is not right, 3 refused as a duplicate,
            4 refused because it holds a secret, 5 no such entry (or it has ended)

examples:
  nsit add --rule 'Run the tests with pnpm test, never npm test.' \\
           --why 'The lockfile is pnpm'\\''s and npm rewrites it.' --command 'npm test'
  nsit add --rule 'Leave the pricing page alone.' --why 'The redesign will replace it.' \\
           --path 'src/pages/pricing/**' --until 'the redesign branch is merged'
  nsit supersede run-tests-pnpm-test-never-npm --rule '...' --why '...'
  nsit retire leave-pricing-page-alone --why 'The redesign branch was merged.'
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
    parser.add_argument("--who", help="who decided it (default: the git user name)")
    parser.add_argument("--when", metavar="YYYY-MM-DD", help="when it was decided (default: today)")
    parser.add_argument("--path", action="append", default=[], metavar="GLOB", help="files it applies to, like 'src/billing/**' (can repeat)")
    parser.add_argument("--command", action="append", default=[], metavar="TEXT", help="a shell command it applies to, like 'npm test' (can repeat)")
    parser.add_argument("--task", action="append", default=[], metavar="WORD", help="a kind of work it applies to, like 'release' (can repeat)")
    parser.add_argument("--everywhere", action="store_true", help="it applies to all work in the project")
    parser.add_argument("--until", help="when it ends, like 'the redesign branch is merged' ('' for no end)")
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

    supersede = action("supersede", "replace an entry with a new rule; scope and end carry over unless given")
    supersede.add_argument("id")
    _content_options(supersede, new=True)

    retire = action("retire", "end an entry that no longer applies")
    retire.add_argument("id")
    retire.add_argument("--why", required=True, help="why it ended")

    listing = action("list", "show the active entries")
    listing.add_argument("--all", action="store_true", help="also show superseded and retired entries")

    show = action("show", "print one entry file")
    show.add_argument("id")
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
    near = [
        item
        for item in entries
        if item.status == "active" and item.id != entry.id and item.id not in skip and dedupe.related(item.rule, entry.rule)
    ]
    if near:
        run.say("on the same subject; check that they still hold together:")
        for item in near[:3]:
            run.say('  %s: "%s"' % (item.id, item.rule))


def _add(args: argparse.Namespace, run: Run) -> int:
    scope = _scope(args)
    if scope is None:
        raise Stop(USAGE, "say where it applies: --path, --command or --task (each can repeat), or --everywhere")
    entry = Entry(
        rule=clean(args.rule),
        why=clean(args.why),
        who=clean(args.who or run.who()),
        when=_when(args, run),
        paths=scope[0],
        commands=scope[1],
        tasks=scope[2],
        until=clean(args.until or ""),
        source=clean(args.source or "chat"),
    )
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
    run.store.save(entry)
    run.say("saved %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    _describe(run, entry, entries)
    return OK


def _update(args: argparse.Namespace, run: Run) -> int:
    entry, entries = _active(run, args.id)
    old_rule = entry.rule
    changed = False
    for name in ("rule", "why", "who", "until", "source"):
        value = getattr(args, name)
        if value is not None:
            setattr(entry, name, clean(value))
            changed = True
    if args.when is not None:
        entry.when = _when(args, run)
        changed = True
    scope = _scope(args)
    if scope is not None:
        entry.paths, entry.commands, entry.tasks = scope
        changed = True
    if not changed:
        raise Stop(USAGE, "nothing to change: give at least one of --rule, --why, --who, --when, --until, --source or a scope")
    entry.updated = run.today
    _check(run, entry)
    if not dedupe.same(old_rule, entry.rule):
        _check_new_rule(entry, entries, args.distinct_from, skip=(entry.id,))
    run.store.save(entry)
    run.say("updated %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    _describe(run, entry, entries)
    return OK


def _supersede(args: argparse.Namespace, run: Run) -> int:
    old, entries = _active(run, args.id)
    scope = _scope(args) or (list(old.paths), list(old.commands), list(old.tasks))
    new = Entry(
        rule=clean(args.rule),
        why=clean(args.why),
        who=clean(args.who or run.who()),
        when=_when(args, run),
        paths=scope[0],
        commands=scope[1],
        tasks=scope[2],
        until=clean(old.until if args.until is None else args.until),
        source=clean(args.source or "chat"),
        supersedes=old.id,
    )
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
        if entry.status != "active":
            line += "  (%s%s)" % (entry.status, " by " + entry.superseded_by if entry.superseded_by else "")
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


ACTIONS = {"add": _add, "update": _update, "supersede": _supersede, "retire": _retire, "list": _list, "show": _show}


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
