import os
import stat
import unittest

from helpers import ProjectCase

from nsit.store import Entry, Store, clean, find_root, format_entry, parse_entry, slug, validate


def entry(**fields):
    base = dict(id="use-pnpm", rule="Use pnpm.", why="The lockfile is pnpm's.", who="Ada Example", when="2026-12-06", source="chat")
    base.update(fields)
    return Entry(**base)


class FormatTest(unittest.TestCase):
    def test_an_entry_says_everything_it_must(self):
        text = format_entry(entry(commands=["npm test"], until="the redesign is merged"))
        self.assertEqual(
            text,
            "---\n"
            "id: use-pnpm\n"
            "status: active\n"
            'rule: "Use pnpm."\n'
            'why: "The lockfile is pnpm\'s."\n'
            'who: "Ada Example"\n'
            "when: 2026-12-06\n"
            "applies: scoped\n"
            'commands: ["npm test"]\n'
            'until: "the redesign is merged"\n'
            'source: "chat"\n'
            "---\n",
        )

    def test_an_unscoped_entry_says_everywhere(self):
        text = format_entry(entry())
        self.assertIn("applies: everywhere\n", text)
        self.assertNotIn("paths:", text)

    def test_awkward_text_survives_a_round_trip(self):
        rule = 'Say "no": never use `rm -rf` # really, C:\\temp too – naïve ☃ [x] {y}'
        first = entry(rule=rule, paths=["src/**/*.{ts,tsx}", "docs/a, b.md"], tasks=["release: prod"])
        second, problems = parse_entry(format_entry(first))
        self.assertEqual(problems, [])
        self.assertEqual(second.rule, rule)
        self.assertEqual(second.paths, ["src/**/*.{ts,tsx}", "docs/a, b.md"])
        self.assertEqual(second.tasks, ["release: prod"])
        self.assertEqual(format_entry(second), format_entry(first))

    def test_unknown_lines_and_notes_are_kept(self):
        text = '---\nid: x\nstatus: active\nrule: "R."\nwhy: "W."\nwho: "A"\nwhen: 2026-12-06\napplies: everywhere\nuntil: ""\nsource: "chat"\ncheck: date 2027-01-01\n---\n\nSome notes.\nSecond line.\n'
        parsed, problems = parse_entry(text)
        self.assertEqual(problems, [])
        self.assertEqual(parsed.extra, [("check", "date 2027-01-01")])
        self.assertEqual(format_entry(parsed), text)


class ParseTest(unittest.TestCase):
    def test_an_entry_written_by_hand_loads(self):
        text = (
            "---\n"
            "id: tabs-in-makefiles\n"
            "status: active\n"
            "rule: Use tabs in Makefiles: make needs them\n"
            "why: 'make rejects spaces'\n"
            "who: Ada\n"
            "when: 2026-12-06\n"
            "applies: scoped\n"
            "paths: Makefile, **/*.mk\n"
            "tasks: [build, release]\n"
            "until:\n"
            "source: chat\n"
            "---\n"
        )
        parsed, problems = parse_entry(text)
        self.assertEqual(problems, [])
        self.assertEqual(parsed.rule, "Use tabs in Makefiles: make needs them")
        self.assertEqual(parsed.why, "make rejects spaces")
        self.assertEqual(parsed.paths, ["Makefile", "**/*.mk"])
        self.assertEqual(parsed.tasks, ["build", "release"])
        self.assertEqual(parsed.until, "")
        self.assertEqual(validate(parsed), [])

    def test_a_file_that_is_not_an_entry(self):
        self.assertEqual(parse_entry("# Notes\n")[0], None)
        self.assertEqual(parse_entry("---\nid: x\n")[0], None)

    def test_bad_lines_are_reported_not_fatal(self):
        parsed, problems = parse_entry("---\nrule: A\nthis is not a pair\nrule: B\n---\n")
        self.assertEqual(parsed.rule, "A")
        self.assertEqual(problems, ["line 3 is not 'key: value'", "'rule' is there twice"])


class ValidateTest(unittest.TestCase):
    def test_a_good_entry_has_no_problems(self):
        self.assertEqual(validate(entry()), [])

    def test_what_must_be_there(self):
        problems = validate(entry(why="", who="", when="6 Dec"))
        self.assertEqual(problems, ["'why' is empty", "'who' is empty", "'when' must be a date like 2026-12-06"])

    def test_dates_are_real_dates(self):
        self.assertIn("'when' must be a date like 2026-12-06", validate(entry(when="2026-02-30")))

    def test_entries_stay_short(self):
        self.assertEqual(validate(entry(rule="x" * 201)), ["'rule' is 201 characters; keep it to 200"])
        self.assertEqual(validate(entry(paths=["p%d" % n for n in range(13)])), ["'paths' has 13 items; keep it to 12"])

    def test_id_and_status(self):
        self.assertTrue(validate(entry(id="Has Spaces")))
        self.assertEqual(validate(entry(status="paused")), ["status must be one of: active, superseded, retired, expired"])

    def test_applies_must_match_the_scope(self):
        self.assertTrue(validate(entry(applies="everywhere", paths=["src/**"])))
        self.assertTrue(validate(entry(applies="scoped")))


class StoreTest(ProjectCase):
    def test_save_then_load(self):
        self.store.save(entry(id="b-rule", when="2026-12-02"))
        self.store.save(entry(id="a-rule", when="2026-12-05"))
        entries, unreadable = self.store.load()
        self.assertEqual([item.id for item in entries], ["b-rule", "a-rule"])  # oldest first
        self.assertEqual(unreadable, [])
        self.assertEqual(self.files(), ["a-rule.md", "b-rule.md"])  # and no temporary file is left

    def test_a_saved_file_is_readable_like_any_other(self):
        path = self.store.save(entry())
        mask = os.umask(0)
        os.umask(mask)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o666 & ~mask)

    def test_an_invalid_entry_is_not_written(self):
        with self.assertRaises(ValueError):
            self.store.save(entry(why=""))
        self.assertEqual(self.files(), [])

    def test_the_file_name_is_the_id(self):
        self.write(".never-say-it-twice/entries/real-name.md", format_entry(entry(id="other-name")))
        (loaded,), _ = self.store.load()
        self.assertEqual(loaded.id, "real-name")
        self.assertEqual(loaded.problems, ["its id line says 'other-name'"])

    def test_what_is_not_an_entry_is_skipped_or_reported(self):
        self.store.save(entry())
        self.write(".never-say-it-twice/entries/README.md", "# About this folder\n")
        self.write(".never-say-it-twice/entries/.hidden.md", "x")
        self.write(".never-say-it-twice/entries/notes.txt", "x")
        self.write(".never-say-it-twice/entries/broken.md", "no header here\n")
        self.write(".never-say-it-twice/entries/empty.md", "---\nid: empty\n---\n")
        entries, unreadable = self.store.load()
        self.assertEqual([item.id for item in entries], ["use-pnpm"])
        self.assertEqual(unreadable, [("broken.md", "does not start with a '---' line"), ("empty.md", "has no rule")])

    def test_an_applies_line_that_contradicts_the_lists_is_reported(self):
        text = format_entry(entry(paths=["src/**"])).replace("applies: scoped", "applies: everywhere")
        self.write(".never-say-it-twice/entries/use-pnpm.md", text)
        (loaded,), _ = self.store.load()
        self.assertEqual(loaded.problems, ["'applies' says everywhere, but paths, commands or tasks are listed"])
        self.assertTrue(loaded.scoped)  # the lists decide

    def test_no_store_yet(self):
        self.assertEqual(self.store.load(), ([], []))
        self.assertEqual(self.store.get("anything"), None)

    def test_free_id(self):
        self.assertEqual(self.store.free_id("use-pnpm"), "use-pnpm")
        self.store.save(entry())
        self.assertEqual(self.store.free_id("use-pnpm"), "use-pnpm-2")
        self.store.save(entry(id="use-pnpm-2"))
        self.assertEqual(self.store.free_id("use-pnpm"), "use-pnpm-3")


class FindRootTest(ProjectCase):
    def folder(self, *parts):
        path = os.path.join(self.root, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def test_a_plain_folder_is_its_own_root(self):
        self.assertEqual(find_root(self.folder("project")), self.folder("project"))

    def test_a_subfolder_shares_the_store_of_its_repository(self):
        self.folder("repo", ".git")
        self.folder("repo", ".never-say-it-twice", "entries")
        self.assertEqual(find_root(self.folder("repo", "packages", "api")), self.folder("repo"))

    def test_without_a_store_above_the_start_folder_is_the_root(self):
        self.folder("repo", ".git")
        self.assertEqual(find_root(self.folder("repo", "packages", "api")), self.folder("repo", "packages", "api"))

    def test_the_nearest_store_wins(self):
        self.folder("repo", ".git")
        self.folder("repo", ".never-say-it-twice", "entries")
        self.folder("repo", "packages", "api", ".never-say-it-twice", "entries")
        self.assertEqual(find_root(self.folder("repo", "packages", "api", "src")), self.folder("repo", "packages", "api"))

    def test_a_store_above_the_repository_is_not_used(self):
        self.folder(".never-say-it-twice", "entries")
        self.folder("repo", ".git")
        self.assertEqual(find_root(self.folder("repo", "src")), self.folder("repo", "src"))

    def test_a_store_above_a_folder_that_is_no_repository_is_not_used(self):
        self.folder(".never-say-it-twice", "entries")
        self.assertEqual(find_root(self.folder("project")), self.folder("project"))


class WordsTest(unittest.TestCase):
    def test_clean_makes_one_line(self):
        self.assertEqual(clean("  two\n lines\t and\u2028more  "), "two lines and more")

    def test_slug(self):
        self.assertEqual(slug("Run the tests with pnpm test, never npm test."), "run-tests-pnpm-test-never-npm")
        self.assertEqual(slug("Use the café's API"), "use-cafes-api")
        self.assertEqual(slug("Use bun, not pnpm or npm, in this repo."), "use-bun-not-pnpm-npm")  # no dangling "this"
        self.assertEqual(slug("Leave src/legacy alone; do not edit it."), "leave-src-legacy-alone")
        self.assertEqual(slug("Do not"), "do")
        self.assertEqual(slug("Никогда"), "entry")
        self.assertLessEqual(len(slug("supercalifragilistic " * 8)), 48)


class StoreIsPlainTest(unittest.TestCase):
    def test_store_takes_any_folder(self):
        self.assertTrue(Store("/tmp/x").path("a").endswith(os.path.join(".never-say-it-twice", "entries", "a.md")))


class EndFieldsTest(unittest.TestCase):
    def test_a_check_and_paths_to_come_survive_a_round_trip(self):
        from nsit.store import Entry, format_entry, parse_entry

        one = Entry(
            id="keep-v1", rule="Keep the v1 routes.", why="W.", who="Ada", when="2026-12-01", source="chat",
            paths=["src/routes/**", "src/v1/**"], paths_to_come=["src/v1/**"], until="the redesign is in", until_check="branch redesign @0123456789ab",
        )
        text = format_entry(one)
        self.assertIn('paths: ["src/routes/**", "src/v1/**"]\npaths_to_come: ["src/v1/**"]\nuntil: "the redesign is in"\nuntil_check: "branch redesign @0123456789ab"\n', text)
        back, problems = parse_entry(text)
        self.assertEqual(problems, [])
        self.assertEqual((back.paths_to_come, back.until, back.until_check), (["src/v1/**"], "the redesign is in", "branch redesign @0123456789ab"))
        self.assertEqual(back.scope_text(), "paths: src/routes/**, src/v1/**")
        self.assertEqual(validate(back), [])

    def test_an_entry_without_them_has_no_such_lines(self):
        from nsit.store import Entry, format_entry

        text = format_entry(Entry(id="x", rule="R.", why="W.", who="A", when="2026-12-01", source="chat"))
        self.assertNotIn("until_check", text)
        self.assertNotIn("paths_to_come", text)

    def test_checks(self):
        from nsit.store import parse_check

        self.assertEqual(parse_check("branch redesign"), ("branch", "redesign", ""))
        self.assertEqual(parse_check("branch feature/new-pricing @0123456789ab"), ("branch", "feature/new-pricing", "0123456789ab"))
        self.assertEqual(parse_check("tag v2.*"), ("tag", "v2.*", ""))
        self.assertEqual(parse_check("path ./docs/api v2.md"), ("path", "docs/api v2.md", ""))
        self.assertEqual(parse_check("gone src/legacy/"), ("gone", "src/legacy", ""))
        for text in ("", "merged redesign", "branch", "branch a b", "branch x @zzz", "branch x.lock", "tag a b", "path /abs", "gone ../x", "path C:/x"):
            self.assertIsNone(parse_check(text), text)

    def test_a_check_that_cannot_be_read_is_a_problem_of_the_entry(self):
        self.assertEqual(validate(entry(until_check="merged redesign")), ["'until_check' must be 'branch NAME', 'tag NAME', 'path PATH' or 'gone PATH'"])
        self.assertEqual(validate(entry(until_check="tag v2.0", status="expired", ended="2026-12-07", ended_why="Ended by the plugin: the tag v2.0 exists.")), [])


class BreakFieldsTest(ProjectCase):
    def entry(self, **fields):
        values = dict(id="no-edits", rule="Never edit generated/ by hand.", why="W.", who="Ada", when="2026-12-01", breaks_paths=["generated/**"])
        values.update(fields)
        return Entry(**values)

    def test_what_breaks_an_entry_and_its_block_are_written_and_read_back(self):
        entry = self.entry(
            breaks_commands=["npm install*", "git push * main"], instead="Run make gen.", block="on", block_since="2026-12-07",
            block_why="Done again after the reminder in the same session.", broken="2", broken_last="2026-12-07",
        )
        self.store.save(entry)
        text = self.read("no-edits")
        for line in (
            'breaks_commands: ["npm install*", "git push * main"]\n', 'breaks_paths: ["generated/**"]\n', 'instead: "Run make gen."\n', "block: on\n",
            "block_since: 2026-12-07\n", 'block_why: "Done again after the reminder in the same session."\n', "broken: 2\n", "broken_last: 2026-12-07\n",
        ):
            self.assertIn(line, text)
        self.assertIn("applies: everywhere\n", text)  # what breaks it is not where it applies
        (loaded,), _unreadable = self.store.load()
        self.assertEqual(loaded.problems, [])
        self.assertEqual((loaded.breaks_commands, loaded.breaks_paths), (["npm install*", "git push * main"], ["generated/**"]))
        self.assertTrue(loaded.guarded)
        self.assertTrue(loaded.blocked)
        self.assertEqual(loaded.times_broken, 2)
        self.assertEqual(loaded.breaks_text(), "running `npm install*`, `git push * main`; changing `generated/**`")
        self.assertEqual(format_entry(loaded), text)

    def test_an_entry_without_them_is_written_as_before(self):
        self.store.save(Entry(id="plain", rule="R.", why="W.", who="Ada", when="2026-12-01"))
        text = self.read("plain")
        for word in ("breaks", "block", "broken", "instead"):
            self.assertNotIn(word, text)
        (loaded,), _unreadable = self.store.load()
        self.assertFalse(loaded.guarded)
        self.assertFalse(loaded.blocked)
        self.assertEqual(loaded.times_broken, 0)

    def test_what_is_wrong_with_them(self):
        self.assertEqual(validate(self.entry(block="on")), [])
        self.assertEqual(validate(self.entry(block="off")), [])
        self.assertIn("'block' must be 'on' or 'off'", validate(self.entry(block="yes")))
        self.assertIn("'block' is on, but no action is named in breaks_commands or breaks_paths", validate(self.entry(block="on", breaks_paths=[])))
        self.assertIn("'broken' must be a number", validate(self.entry(broken="twice")))
        self.assertIn("'broken_last' must be a date like 2026-12-06", validate(self.entry(broken_last="yesterday")))
        self.assertIn("'block_since' must be a date like 2026-12-06", validate(self.entry(block_since="7 Dec")))
        self.assertIn("'instead' is 201 characters; keep it to 200", validate(self.entry(instead="x" * 201)))
        self.assertIn("'breaks_paths' has 13 items; keep it to 12", validate(self.entry(breaks_paths=["a%d" % number for number in range(13)])))
        self.assertFalse(self.entry(block="off").blocked)  # lifted by the person

    def test_every_new_field_is_scanned_for_secrets(self):
        entry = self.entry(breaks_commands=["cmd-word"], instead="instead-word", block_why="why-word", block="on", block_since="2026-12-07", broken="3", broken_last="2026-12-08")
        texts = entry.texts()
        for word in ("cmd-word", "generated/**", "instead-word", "why-word", "2026-12-07", "2026-12-08"):
            self.assertIn(word, texts)


if __name__ == "__main__":
    unittest.main()
