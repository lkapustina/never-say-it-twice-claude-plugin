"""nsit: the one command that writes the project memory.

    nsit add        keep a new entry
    nsit update     change an entry that is still right in substance
    nsit supersede  replace an entry with a new one
    nsit retire     end an entry
    nsit unblock    lift the block of an entry
    nsit allow      let a blocked action through for the rest of this turn
    nsit list       show the entries
    nsit show       print one entry file

Every write checks the entry, refuses secrets and duplicates, and then writes one file.

Inside a Claude Code session the plugin's PreToolUse hook (guard.py) lets `unblock` and `allow`,
and a change to an entry that has a block, through only in a turn in which the person's message
asked for it. In the person's own terminal nothing stands in the way.
"""
import argparse
import datetime
import os
import subprocess
import sys
from typing import List, Optional, Sequence, Tuple

from . import dedupe, gitlocal, secretscan, stale, until
from .scope import path_regex
from .store import ID_RE, Entry, Store, clean, find_root, is_date, parse_check, slug, validate

OK, FAILED, USAGE, DUPLICATE, SECRET, MISSING = 0, 1, 2, 3, 4, 5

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
  nsit update no-push-main --breaks-command 'git push * main' --block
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
    parser.add_argument("--until", metavar="DAY-OR-TEXT", help="when it ends: a day like 2026-12-11 (it holds through that day, then ends by itself), or words like 'the client signs off' ('' for no end)")
    parser.add_argument("--until-branch", metavar="NAME", help="it ends by itself when this git branch is merged into the main branch, or is gone")
    parser.add_argument("--until-tag", metavar="NAME", help="it ends by itself when this git tag exists")
    parser.add_argument("--until-path", metavar="PATH", help="it ends by itself when this file or folder exists")
    parser.add_argument("--until-gone", metavar="PATH", help="it ends by itself when this file or folder is gone")
    parser.add_argument("--breaks-command", action="append", default=[], metavar="TEXT", help="a command that breaks the rule when it runs, like 'npm install*' or 'git push * main' (can repeat)")
    parser.add_argument("--breaks-path", action="append", default=[], metavar="GLOB", help="files that break the rule when they are changed, like 'generated/**' (can repeat)")
    parser.add_argument("--instead", metavar="TEXT", help="what to do instead of the action that breaks the rule")
    parser.add_argument("--block", action="store_true", help="the rule was broken again: from now on the plugin denies the actions that break it")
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
        if breaks or args.block:
            raise Stop(USAGE, "--no-breaks cannot go together with --breaks-command, --breaks-path or --block")
        entry.breaks_commands, entry.breaks_paths = [], []
        entry.block = entry.block_since = entry.block_why = ""
        changed = True
    elif breaks:
        entry.breaks_commands, entry.breaks_paths = breaks
        changed = True
    if args.instead is not None:
        entry.instead = clean(args.instead)
        changed = True
    if args.block:
        if not entry.guarded:
            raise Stop(USAGE, "--block needs the action that breaks the rule: add --breaks-command '...' or --breaks-path '...'")
        if entry.block != "on":
            entry.block_since = run.today
        entry.block, entry.block_why = "on", "The person said the rule was broken again."
        entry.broken, entry.broken_last = str(entry.times_broken + 1), run.today
        changed = True
    return changed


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
        return text, ""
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
        who=clean(args.who or run.who()),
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
    run.store.save(entry)
    run.say("saved %s (%s)" % (entry.id, run.store.relative_path(entry.id)))
    _describe(run, entry, entries)
    return OK


def _update(args: argparse.Namespace, run: Run) -> int:
    entry, entries = _active(run, args.id)
    old_rule = entry.rule
    changed = False
    for name in ("rule", "why", "who", "source"):
        value = getattr(args, name)
        if value is not None:
            setattr(entry, name, clean(value))
            changed = True
    end = _end(args, run)
    if end is not None:  # a new end replaces the old one, words and check together
        entry.until, entry.until_check = end
        changed = True
    if args.when is not None:
        entry.when = _when(args, run)
        changed = True
    scope = _scope(args)
    if scope is not None:
        entry.paths_to_come = _to_come(run, scope[0], entry.paths, entry.paths_to_come)
        entry.paths, entry.commands, entry.tasks = scope
        changed = True
    changed = _apply_breaks(args, run, entry) or changed
    if not changed:
        raise Stop(USAGE, "nothing to change: give at least one of --rule, --why, --who, --when, --until, --source, a scope, or what breaks it")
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
    end = _end(args, run) or (old.until, old.until_check)
    new = Entry(
        rule=clean(args.rule),
        why=clean(args.why),
        who=clean(args.who or run.who()),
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


ACTIONS = {
    "add": _add, "update": _update, "supersede": _supersede, "retire": _retire, "unblock": _unblock, "allow": _allow,
    "list": _list, "show": _show,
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
