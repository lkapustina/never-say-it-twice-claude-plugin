"""The project's instruction files next to the memory: which lines are on an entry's subject, and what there is to tidy."""
import os
import unittest

from helpers import HookCase, ProjectCase

from nsit import instructions, tidy
from nsit.store import Entry

CLAUDE_MD = """# Shop

A small web shop: React front end, Node API, Postgres.

## Setup

- Use npm for all installs.
- Node 20 is required; use `nvm use` before anything else.

```bash
npm install
npm run dev
```

## Tests

- Run the unit tests with `npm test` before every commit.
- Put test files under `tests/`, mirroring the source tree.

## Code style

- Components are default exports, one per file.
- Use the project logger, never `console.log`.
- Errors in handlers are wrapped with `unwrap_or_report()`.

<!-- a note to ourselves:
- Use yarn for all installs.
-->

## Git

- Never push to main directly; open a pull request.
- Squash-merge pull requests.

## Do not touch

- Files under `generated/` are built from `schema/`: never edit them by hand, run `make gen`.
- Deploys go out on Tuesdays from the `release` branch.
- Use the project logger, never `console.log`.
"""


def entry(entry_id, rule, **fields):
    values = dict(id=entry_id, rule=rule, why="W.", who="Ada", when="2026-12-01", source="chat")
    values.update(fields)
    return Entry(**values)


class FilesCase(ProjectCase):
    def setUp(self):
        ProjectCase.setUp(self)
        self.write("CLAUDE.md", CLAUDE_MD)

    def found(self, rule, more=()):
        return [(item.near, item.line.place) for item in instructions.Files(self.root).on_subject(rule, more)]


class ReadingTest(FilesCase):
    def test_the_files_claude_code_loads_by_itself(self):
        self.write(".claude/CLAUDE.md", "- Use tabs in Makefiles only.\n")
        self.write("CLAUDE.local.md", "- My editor formats on save, leave whitespace alone.\n")
        self.write("packages/api/CLAUDE.md", "- The API package uses fastify, not express.\n")
        self.write("node_modules/dep/CLAUDE.md", "- Somebody else's instructions for their package.\n")
        self.write("docs/README.md", "- Not an instruction file at all, whatever it says.\n")
        files = instructions.Files(self.root)
        self.assertEqual([name for name, _count in files.sizes], ["CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md", "packages/api/CLAUDE.md"])
        self.assertEqual(dict(files.sizes)["CLAUDE.md"], CLAUDE_MD.count("\n"))

    def test_only_lines_that_instruct_are_lines(self):
        files = instructions.Files(self.root)
        texts = [line.text for line in files.lines]
        self.assertIn("- Use npm for all installs.", texts)
        self.assertIn("A small web shop: React front end, Node API, Postgres.", texts)
        for text in ("# Shop", "## Setup", "npm install", "npm run dev", "```bash", "- Use yarn for all installs.", ""):
            self.assertNotIn(text, texts)
        (line,) = [line for line in files.lines if line.text.startswith("- Use npm")]
        self.assertEqual(line.place, "CLAUDE.md:7")

    def test_no_instruction_files_is_no_problem(self):
        os.unlink(os.path.join(self.root, "CLAUDE.md"))
        files = instructions.Files(self.root)
        self.assertFalse(files)
        self.assertEqual(files.on_subject("Use pnpm."), [])
        self.assertEqual(files.twice(), [])
        self.assertEqual(tidy.look(files, [entry("a", "Use pnpm.")], "2026-12-07"), [])

    def test_a_huge_file_a_link_and_a_deep_tree_are_left_alone(self):
        self.write("big/CLAUDE.md", "- A line that says something about nothing in particular.\n" * 6000)  # over the size cap
        os.symlink(os.path.join(self.root, "CLAUDE.md"), os.path.join(self.root, "CLAUDE.local.md"))
        self.write("a/b/c/d/e/CLAUDE.md", "- Too deep to be looked for.\n")
        names = [name for name, _count in instructions.Files(self.root).sizes]
        self.assertEqual(names, ["CLAUDE.md"])
        self.assertEqual(instructions.Files(self.root, seconds=-1.0).sizes[0][0], "CLAUDE.md")  # no time to look in subfolders: the top files still count


class SubjectTest(FilesCase):
    def test_a_line_the_rule_contradicts(self):
        self.assertEqual(self.found("Install packages with pnpm, never npm.", ["npm install"])[0][1], "CLAUDE.md:7")
        self.assertIn("CLAUDE.md:7", [place for _near, place in self.found("We moved to pnpm: use pnpm for all installs.")])  # no word in common but "install": npm and pnpm are one kind
        self.assertEqual(self.found("Tests go next to the source file, not in tests/."), [("related", "CLAUDE.md:18")])
        self.assertEqual(self.found("No default exports; use named exports."), [("alike", "CLAUDE.md:22")])
        self.assertEqual(self.found("Deploys happen on Thursdays."), [("related", "CLAUDE.md:38")])

    def test_a_line_that_says_the_same(self):
        self.assertEqual(self.found("Use the project logger, never console.log."), [("same", "CLAUDE.md:23"), ("same", "CLAUDE.md:39")])
        self.assertEqual(self.found("Never push to main; open a pull request.")[0], ("same", "CLAUDE.md:32"))
        self.assertEqual(self.found("Never edit files in generated/ by hand; change schema/ and run make gen.")[0][1], "CLAUDE.md:37")

    def test_the_same_words_with_a_not_are_not_the_same(self):
        self.assertEqual(self.found("Always push to main directly; never open a pull request.")[0], ("alike", "CLAUDE.md:32"))

    def test_one_name_that_only_one_line_has(self):
        self.assertEqual(self.found("unwrap_or_report is not needed in the health check handler."), [("related", "CLAUDE.md:24")])

    def test_other_subjects_point_at_nothing(self):
        for rule in (
            "Use UTC for every timestamp we store.",
            "The client wants the report as a PDF.",
            "Keep every PR under 400 changed lines.",
            "Leave the pricing page alone until the redesign is merged.",
            "Run the build before you open the file.",
            "Use the main config for the worker.",
        ):
            self.assertEqual(self.found(rule), [], rule)

    def test_lines_that_are_there_twice_and_a_file_over_its_budget(self):
        files = instructions.Files(self.root)
        self.assertEqual([(one.place, other.place) for one, other in files.twice()], [("CLAUDE.md:23", "CLAUDE.md:39")])
        self.assertEqual(files.over_budget(), [])
        self.write("CLAUDE.md", CLAUDE_MD + "\n".join("- Line %d of many about subject %d." % (number, number) for number in range(180)) + "\n")
        self.assertEqual(instructions.Files(self.root).over_budget(), [("CLAUDE.md", CLAUDE_MD.count("\n") + 180)])


class TidyTest(FilesCase):
    def notes(self, entries, today="2026-12-07", **more):
        return [(note.kind, note.text) for note in tidy.look(instructions.Files(self.root), entries, today, **more)]

    def test_a_line_that_repeats_or_contradicts_an_active_entry(self):
        notes = self.notes([entry("logger", "Use the project logger, never console.log."), entry("utc", "Use UTC for every timestamp we store.")])
        self.assertEqual(
            notes,
            [
                ("repeat", '`CLAUDE.md:23` says the same as entry `logger`, or contradicts it: "- Use the project logger, never `console.log`."'),
                ("repeat", '`CLAUDE.md:39` says the same as entry `logger`, or contradicts it: "- Use the project logger, never `console.log`."'),
            ],
        )

    def test_a_line_that_still_says_what_an_ended_entry_said(self):
        ended = entry("no-direct-push", "Never push to main directly; open a pull request.", status="retired", ended="2026-12-01", ended_why="We use a merge queue now.")
        self.assertEqual(
            self.notes([ended]),
            [
                ("ended", '`CLAUDE.md:32` still says what entry `no-direct-push` said, which ended on 2026-12-01: "- Never push to main directly; open a pull request."'),
                ("twice", '`CLAUDE.md:23` and `CLAUDE.md:39` say the same thing: "- Use the project logger, never `console.log`."'),
            ],
        )
        ended.ended = "2026-10-01"  # long ago: the line may have been put back on purpose
        self.assertEqual([kind for kind, _text in self.notes([ended])], ["twice"])
        ended.status, ended.ended = "superseded", "2026-12-01"  # the entry that replaced it speaks for the subject
        self.assertEqual([kind for kind, _text in self.notes([ended])], ["twice"])

    def test_lines_twice_a_file_over_budget_and_entries_alike(self):
        self.write("CLAUDE.md", CLAUDE_MD + "\n".join("- Line %d of many about subject %d." % (number, number) for number in range(180)) + "\n")
        notes = self.notes([entry("a", "Retry failed webhook deliveries three times."), entry("b", "Retry the failed webhook deliveries five times.")])
        self.assertEqual([kind for kind, _text in notes], ["twice", "budget", "alike"])
        self.assertIn("`CLAUDE.md` has %d lines; such a file works best under 200" % (CLAUDE_MD.count("\n") + 180), notes[1][1])
        self.assertIn("entries `a` and `b` are on the same subject", notes[2][1])

    def test_on_request_also_the_lines_that_are_only_on_the_subject(self):
        entries = [entry("thursdays", "Deploys happen on Thursdays.")]
        self.assertEqual([kind for kind, _text in self.notes(entries)], ["twice"])
        wide = self.notes(entries, wide=True)
        self.assertEqual(wide[0], ("subject", '`CLAUDE.md:38` is on the subject of entry `thursdays`; check that the two agree: "- Deploys go out on Tuesdays from the `release` branch."'))

    def test_on_request_also_lines_said_twice_in_other_words(self):
        self.write("CLAUDE.md", "# Git\n\n- Commit messages are written in the imperative mood.\n- Squash-merge pull requests.\n\n# Style\n\n- Write commit messages in the imperative mood.\n- Never write commit messages in the past tense.\n")
        self.assertEqual(self.notes([]), [])  # at the start of a session: only lines in the same words
        self.assertEqual(self.notes([], wide=True), [("twice", '`CLAUDE.md:3` and `CLAUDE.md:8` say the same thing: "- Commit messages are written in the imperative mood."')])
        self.assertIn("`CLAUDE.md:3` and `CLAUDE.md:8` say the same thing", self.nsit("tidy")[1])

    def test_it_stops_with_what_it_has_when_it_takes_too_long(self):
        self.assertEqual(self.notes([entry("logger", "Use the project logger, never console.log.")], seconds=-1.0), [])


class NothingIsWrittenTest(HookCase):
    def test_no_command_and_no_hook_changes_an_instruction_file(self):
        paths = [self.write("CLAUDE.md", CLAUDE_MD), self.write(".claude/CLAUDE.md", "- Use npm for all installs.\n"), self.write("CLAUDE.local.md", "- Deploys go out on Tuesdays.\n")]
        for path in paths:
            os.utime(path, (1000000000, 1000000000))
        self.assertEqual(self.nsit("add", "--rule", "Install packages with pnpm, never npm.", "--why", "We moved to pnpm.", "--command", "npm install")[0], 0)
        self.assertEqual(self.nsit("add", "--id", "deploys", "--rule", "Deploys go out on Thursdays.", "--why", "Ops asked.", "--everywhere", "--until", "2026-12-06")[0], 0)
        self.assertEqual(self.nsit("update", "install-packages-pnpm-never-npm", "--why", "The lockfile is pnpm's.")[0], 0)
        self.assertEqual(self.nsit("supersede", "install-packages-pnpm-never-npm", "--rule", "Install packages with bun.", "--why", "Faster.")[0], 0)
        self.assertEqual(self.nsit("retire", "install-packages-bun", "--why", "Back to pnpm.")[0], 0)
        self.assertEqual(self.nsit("tidy")[0], 0)
        self.starts(today="2026-12-08")
        self.says("Fix the header.")
        for path, text in zip(paths, (CLAUDE_MD, "- Use npm for all installs.\n", "- Deploys go out on Tuesdays.\n")):
            with open(path, encoding="utf-8") as handle:
                self.assertEqual(handle.read(), text)
            self.assertEqual(int(os.path.getmtime(path)), 1000000000)


class CommandTest(FilesCase):
    def test_a_new_entry_is_shown_the_lines_on_its_subject(self):
        code, out, err = self.nsit("add", "--rule", "Install packages with pnpm, never npm.", "--why", "We moved to pnpm in December.", "--command", "npm install")
        self.assertEqual(code, 0, err)
        self.assertIn("on the same subject in the project's instruction files:\n  CLAUDE.md:7: - Use npm for all installs.\n", out)
        self.assertIn("One that this entry replaces or contradicts is outdated: remove it with the Edit tool", out)
        self.assertIn("One that says the same as this entry: remove it too, the entry says it now.", out)
        self.assertIn("One about something else: leave it. Tell the person in one line what you changed.", out)

    def test_an_entry_on_another_subject_gets_one_line(self):
        code, out, _err = self.nsit("add", "--rule", "Use UTC for every timestamp we store.", "--why", "Reports mix time zones otherwise.", "--everywhere")
        self.assertEqual(code, 0)
        self.assertNotIn("on the same subject", out)
        self.assertIn("no line of the project's instruction files (CLAUDE.md) matched this entry by its words.", out)
        os.unlink(os.path.join(self.root, "CLAUDE.md"))  # a project without such files: nothing is said about them
        code, out, _err = self.nsit("add", "--rule", "Store money as integer cents.", "--why", "Floats round.", "--everywhere")
        self.assertEqual(code, 0)
        self.assertNotIn("instruction files", out)

    def test_an_entry_that_only_repeats_an_instruction_file_is_not_kept(self):
        for why in ("not stated", "The project logger is used here.", "Use the logger of the project."):
            code, out, err = self.nsit("add", "--rule", "Use the project logger, never console.log.", "--why", why, "--everywhere")
            self.assertEqual(code, 3, why)
            self.assertIn("not saved: CLAUDE.md:23 already says this:\n  - Use the project logger, never `console.log`.", err)
            self.assertIn("An entry that only repeats an instruction file is not kept", err)
            self.assertIn("If the entry adds something the line does not say", err)
        self.assertEqual(self.files(), [])

    def test_an_entry_that_adds_to_the_line_is_kept_and_the_line_is_pointed_at(self):
        for number, more in enumerate((
            ("--why", "Marta: console output breaks the JSON log shipping.", "--everywhere"),
            ("--why", "not stated", "--path", "src/worker/**"),
            ("--why", "not stated", "--everywhere", "--until", "the logging rework lands"),
            ("--why", "not stated", "--breaks-command", "grep -r console.log*"),
        )):
            code, out, err = self.nsit("add", "--id", "logger-%d" % number, "--rule", "Use the project logger, never console.log.", "--distinct-from", "logger-0", *more) if number else self.nsit(
                "add", "--id", "logger-0", "--rule", "Use the project logger, never console.log.", *more)
            self.assertEqual(code, 0, err)
            self.assertIn("  CLAUDE.md:23: - Use the project logger, never `console.log`.\n  CLAUDE.md:39: - Use the project logger, never `console.log`.\n", out)
            self.assertEqual(self.nsit("retire", "logger-%d" % number, "--why", "next case")[0], 0)

    def test_the_opposite_rule_in_the_same_words_is_no_repeat(self):
        code, out, err = self.nsit("add", "--rule", "Always push to main directly; never open a pull request.", "--why", "not stated", "--everywhere")
        self.assertEqual(code, 0, err)
        self.assertIn("  CLAUDE.md:32: - Never push to main directly; open a pull request.", out)

    def test_a_changed_a_replaced_and_an_ended_entry_are_shown_their_lines(self):
        self.assertEqual(self.nsit("add", "--id", "deploys", "--rule", "Deploys go out on Thursdays.", "--why", "Ops asked.", "--everywhere")[0], 0)
        code, out, _err = self.nsit("update", "deploys", "--why", "Ops asked for it in the December planning.")
        self.assertEqual(code, 0)
        self.assertIn("  CLAUDE.md:38: - Deploys go out on Tuesdays from the `release` branch.", out)
        code, out, _err = self.nsit("supersede", "deploys", "--rule", "Ship to production on Fridays only.", "--why", "Ops changed their mind.")
        self.assertEqual(code, 0)
        self.assertIn("  CLAUDE.md:38: - Deploys go out on Tuesdays", out)  # found through the entry it replaces: the new words alone do not lead there
        self.assertEqual(self.nsit("update", out.split()[1], "--rule", "Deploys go out on Fridays only.")[0], 0)
        code, out, _err = self.nsit("retire", out.split()[1], "--why", "Continuous deploys now.")
        self.assertEqual(code, 0)
        self.assertIn("lines of the project's instruction files on the subject of the entry that ended:\n  CLAUDE.md:38: - Deploys go out on Tuesdays", out)
        self.assertIn("One that still says what the ended entry said is outdated: remove or replace it with the Edit tool", out)

    def test_many_lines_are_cut_short(self):
        self.write("CLAUDE.md", "".join("- Deploys of service %d go out on Tuesdays from the release branch.\n" % number for number in range(12)))
        code, out, _err = self.nsit("add", "--rule", "Deploys go out on Thursdays from the release branch.", "--why", "Ops asked.", "--everywhere")
        self.assertEqual(code, 0)
        self.assertEqual(out.count("\n  CLAUDE.md:"), 6)
        self.assertIn("  and 6 more: `nsit tidy` shows what repeats", out)

    def test_a_fault_while_reading_the_files_never_costs_the_entry(self):
        real = instructions.Files

        def broken(*_arguments, **_more):
            raise RuntimeError("boom")

        instructions.Files = broken
        self.addCleanup(setattr, instructions, "Files", real)
        code, out, err = self.nsit("add", "--rule", "Use the project logger, never console.log.", "--why", "not stated", "--everywhere")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("saved use-project-logger-never-console-log", out)


class TidyCommandTest(FilesCase):
    def test_it_shows_all_there_is_and_changes_nothing(self):
        self.assertEqual(self.nsit("add", "--id", "pnpm", "--rule", "Install packages with pnpm, never npm.", "--why", "We moved to pnpm.", "--command", "npm install")[0], 0)
        self.assertEqual(self.nsit("add", "--id", "logger", "--rule", "Use the project logger, never console.log.", "--why", "Marta: console output breaks the log shipping.", "--path", "src/gone/**")[0], 0)
        self.assertEqual(self.nsit("add", "--id", "pushes", "--rule", "Never push to main directly; open a pull request.", "--why", "Main is protected by the release team.", "--everywhere")[0], 0)
        self.assertEqual(self.nsit("retire", "pushes", "--why", "A merge queue does this now.")[0], 0)
        before = dict((name, self.read(name[:-3])) for name in self.files())
        code, out, err = self.nsit("tidy")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("instruction files: CLAUDE.md (%d lines); the budget for one is 200 lines\n" % CLAUDE_MD.count("\n"), out)
        self.assertRegex(out, r"memory: 2 active entries, 1 ended; the list at the start of a session takes \d+ of 9000 characters, with the entries in full\n")
        self.assertIn("to look at (", out)
        self.assertIn('  `CLAUDE.md:7` says the same as entry `pnpm`, or contradicts it: "- Use npm for all installs."\n', out)
        self.assertIn('  `CLAUDE.md:23` says the same as entry `logger`, or contradicts it:', out)
        self.assertIn('  `CLAUDE.md:32` still says what entry `pushes` said, which ended on 2026-12-06:', out)
        self.assertIn("  `CLAUDE.md:17` is on the subject of entry `pnpm`; check that the two agree:", out)
        self.assertTrue(out.rstrip().endswith("Tell the person in one line per change."))
        self.assertEqual(dict((name, self.read(name[:-3])) for name in self.files()), before)
        with open(os.path.join(self.root, "CLAUDE.md"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), CLAUDE_MD)

    def test_nothing_to_tidy(self):
        self.write("CLAUDE.md", "# Shop\n\n- Use npm for all installs.\n")
        self.assertEqual(self.nsit("add", "--rule", "Use UTC for every timestamp we store.", "--why", "Reports mix time zones otherwise.", "--everywhere")[0], 0)
        code, out, _err = self.nsit("tidy")
        self.assertEqual(code, 0)
        self.assertIn("nothing to tidy", out)
        self.assertNotIn("to look at", out)

    def test_an_empty_project(self):
        os.unlink(os.path.join(self.root, "CLAUDE.md"))
        code, out, err = self.nsit("tidy")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("instruction files: none found", out)
        self.assertIn("memory: 0 active entries, 0 ended", out)

    def test_it_says_how_much_room_the_memory_takes_when_it_is_large(self):
        for number in range(70):
            self.store.save(entry("e-%03d" % number, "Rule %03d: never change the public interface of module %03d without a second reviewer from the team." % (number, number), paths=["src/m%03d/**" % number] if number % 2 else []))
        out = self.nsit("tidy")[1]
        self.assertRegex(out, r"memory: 70 active entries, 0 ended; the list at the start of a session takes \d+ of 9000 characters, with the entries in few words( and \d+ left out)?\n")


class IndexTest(HookCase):
    def test_lines_that_repeat_the_memory_are_listed_under_needs_attention(self):
        self.write("CLAUDE.md", CLAUDE_MD)
        self.assertEqual(self.nsit("add", "--id", "logger", "--rule", "Use the project logger, never console.log.", "--why", "Marta: console output breaks the log shipping.", "--everywhere")[0], 0)
        self.assertEqual(self.nsit("add", "--id", "pushes", "--rule", "Never push to main directly; open a pull request.", "--why", "Main is protected by the release team.", "--everywhere")[0], 0)
        self.assertEqual(self.nsit("retire", "pushes", "--why", "A merge queue does this now.")[0], 0)
        index = self.starts(today="2026-12-07")
        attention = index[index.index("## Needs attention"):index.index("## Keeping the memory")]
        self.assertIn("- The instructions are in two places, this memory and the project's instruction files, and must not say one thing twice or two different things.", attention)
        self.assertIn('  - `CLAUDE.md:23` says the same as entry `logger`, or contradicts it: "- Use the project logger, never `console.log`."\n', attention)
        self.assertIn('  - `CLAUDE.md:32` still says what entry `pushes` said, which ended on 2026-12-06:', attention)
        self.assertNotIn("CLAUDE.md:7", attention)  # only lines in nearly the same words: this list is read at every start

    def test_the_list_stays_short_when_there_is_much_to_say(self):
        lines = ["- Rule %d: always review changes to service %d with its owner." % (number, number) for number in range(30)]
        self.write("CLAUDE.md", "\n".join(lines + lines + ["- Filler line %d about nothing %d." % (n, n) for n in range(150)]) + "\n")
        for number in range(12):
            self.store.save(entry("rule-%d" % number, "Rule %d: always review changes to service %d with its owner." % (number, number), why="The owner knows the traps of the service."))
        index = self.starts()
        attention = index[index.index("## Needs attention"):index.index("## Keeping the memory")]
        self.assertEqual(attention.count("\n  - `CLAUDE.md"), 5)
        self.assertRegex(attention, r"  - and \d+ more: `nsit tidy` lists them all\n")
        self.assertLess(len(attention), 1700)
        self.assertLessEqual(len(index), 10000)
        self.assertIn("`CLAUDE.md` has 210 lines; such a file works best under 200", self.nsit("tidy")[1])

    def test_what_the_plugin_ends_is_matched_with_the_lines_that_still_say_it(self):
        self.write("CLAUDE.md", CLAUDE_MD)
        self.assertEqual(self.nsit("add", "--id", "freeze", "--rule", "No deploys on Tuesdays from the release branch.", "--why", "The audit is running.", "--everywhere", "--until", "2026-12-06")[0], 0)
        index = self.starts(today="2026-12-08")
        self.assertIn("## Ended at the start of this session", index)
        self.assertIn('  - `CLAUDE.md:38` is on the subject of entry `freeze`, which ended just now: "- Deploys go out on Tuesdays from the `release` branch."', index)

    def test_an_entry_that_ends_on_a_message_comes_with_its_lines(self):
        self.write("CLAUDE.md", CLAUDE_MD)
        self.assertEqual(self.nsit("add", "--id", "freeze", "--rule", "No deploys on Tuesdays from the release branch.", "--why", "The audit is running.", "--everywhere", "--until-path", "audit-done.txt")[0], 0)
        self.assertEqual(self.says("Fix the header."), "")
        self.write("audit-done.txt", "x")
        note = self.says("Fix the footer.")
        self.assertIn('- "No deploys on Tuesdays from the release branch." Ended because audit-done.txt exists. (id: freeze)', note)
        self.assertIn("Lines of the project's instruction files on the subject of what ended:\n  CLAUDE.md:38: - Deploys go out on Tuesdays from the `release` branch.\n", note)
        self.assertIn("One that still says what the ended entry said is outdated", note)

    def test_a_fault_while_reading_the_files_leaves_the_index_as_it_was(self):
        self.write("CLAUDE.md", CLAUDE_MD)
        self.assertEqual(self.nsit("add", "--id", "logger", "--rule", "Use the project logger, never console.log.", "--why", "Marta: console output breaks the log shipping.", "--everywhere")[0], 0)
        real = instructions.Files

        def broken(*_arguments, **_more):
            raise RuntimeError("boom")

        instructions.Files = broken
        self.addCleanup(setattr, instructions, "Files", real)
        index = self.starts()
        self.assertIn("- Use the project logger, never console.log. Why:", index)
        self.assertNotIn("Needs attention", index)


if __name__ == "__main__":
    unittest.main()
