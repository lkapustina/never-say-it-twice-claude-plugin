"""How often entries come up, and the ones that never do."""
import os
import re
import unittest

from helpers import HookCase

from nsit import usage
from nsit.store import Entry


class UsageCase(HookCase):
    def setUp(self):
        HookCase.setUp(self)
        self.write("src/api/users.ts", "x\n")
        self.zod = self.add("Validate every handler's input with zod.", "--path", "src/api/**", "--when", "2026-09-01")
        self.pnpm = self.add("Run the tests with pnpm test, never npm test.", "--command", "npm test", "--when", "2026-09-01")
        self.release = self.add("Tag a release only from main.", "--task", "release", "--when", "2026-09-01")
        self.cents = self.add("Money amounts are integer cents.", "--when", "2026-09-01")

    def kept(self):
        folder = os.path.join(self.data, "projects")
        names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
        texts = []
        for name in names:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                texts.append(handle.read())
        return names, "".join(texts)

    def known(self):
        return usage.read(self.hook_env, self.root)

    def since(self, day, *lines):
        """Counting began on `day`, with these lines of earlier use."""
        folder = os.path.join(self.data, "projects")
        os.makedirs(folder, exist_ok=True)
        (name,) = [name for name in self.kept()[0]] or [None]
        if name is None:
            usage.record(self.hook_env, self.root, [self.zod], day)
            (name,) = self.kept()[0]
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write("since %s\n" % day + "".join(line + "\n" for line in lines))


class CountingTest(UsageCase):
    def test_an_entry_that_comes_up_is_counted_once_a_session(self):
        self.before("Read", file_path=self.path("src/api/users.ts"))
        self.before("Edit", file_path=self.path("src/api/users.ts"), old_string="a", new_string="b")  # given already: not counted again
        self.before("Bash", command="npm test")  # held back
        self.before("Bash", command="npm test")
        self.says("Prepare the release.")
        known = self.known()
        self.assertEqual(known.counts, {self.zod: 1, self.pnpm: 1, self.release: 1})
        self.assertNotIn(self.cents, known.counts)  # for everywhere: it is in the index, it does not "come up"
        self.session = "the-next-session"
        self.before("Read", file_path=self.path("src/api/users.ts"))
        self.assertEqual(self.known().counts[self.zod], 2)

    def test_a_reminder_and_a_block_count_too(self):
        self.assertEqual(self.nsit("add", "--id", "gen", "--rule", "Never edit generated/ by hand.", "--why", "W.", "--breaks-path", "generated/**")[0], 0)
        self.before("Write", file_path=self.path("generated/a.ts"), content="x")  # the reminder
        self.assertEqual(self.known().counts["gen"], 1)
        self.assertEqual(self.nsit("update", "gen", "--broken")[0], 0)
        self.session = "the-next-session"
        for _attempt in range(3):
            self.assertEqual(self.before("Write", file_path=self.path("generated/a.ts"), content="x")["permissionDecision"], "deny")
        self.assertEqual(self.known().counts["gen"], 2)  # once for this session, however often it is tried

    def test_what_is_kept_is_ids_days_and_counts_outside_the_project(self):
        self.before("Read", file_path=self.path("src/api/users.ts"))
        self.before("Bash", command="npm test --token s3cr3t-value-123456")
        self.says("Prepare the release for the client Acme.")
        names, text = self.kept()
        self.assertEqual(len(names), 1)
        self.assertRegex(names[0], r"^[0-9a-f]{16}\.use$")  # a hash of the project's path, not the path
        for line in text.splitlines():
            self.assertRegex(line, r"^(since \d{4}-\d{2}-\d{2}|[a-z0-9][a-z0-9-]* \d{4}-\d{2}-\d{2}( \d+)?)$")
        for word in ("s3cr3t", "Acme", "token", "users.ts", "client", os.path.basename(self.root)):
            self.assertNotIn(word, text)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".never-say-it-twice", "projects")))
        for entry_id in (self.zod, self.pnpm, self.release):
            self.assertNotIn("count", self.read(entry_id))  # the entry files stay as they were

    def test_many_lines_are_added_up_at_the_start_of_a_session(self):
        self.since("2026-09-01", *["%s 2026-10-%02d" % (self.zod, day % 28 + 1) for day in range(400)] + ["%s 2026-11-02 7" % self.pnpm, "not a line", "x 2026-99-99"])
        usage.begin(self.hook_env, self.root, "2026-12-07")
        _names, text = self.kept()
        self.assertEqual(text, "since 2026-09-01\n%s 2026-11-02 7\n%s 2026-10-28 400\n" % (self.pnpm, self.zod))  # one line per entry, by id
        known = self.known()
        self.assertEqual((known.counts[self.zod], known.last[self.zod], known.since), (400, "2026-10-28", "2026-09-01"))

    def test_without_a_place_for_notes_nothing_is_counted_and_nothing_breaks(self):
        a_file = self.write("a-file", "x")
        self.hook_env.update({"CLAUDE_PLUGIN_DATA": a_file, "TMPDIR": a_file})
        self.before("Bash", command="npm test")
        usage.record(self.hook_env, self.root, [self.zod])
        usage.begin(self.hook_env, self.root)
        self.assertIsNone(self.known())
        self.assertEqual(usage.idle(None, [], "2026-12-07"), [])


class IdleTest(UsageCase):
    def idle(self, today="2026-12-07"):
        entries = self.store.load()[0]
        return [(entry.id, count, last) for entry, count, last in usage.idle(self.known(), entries, today)]

    def test_scoped_entries_that_have_not_come_up_for_a_month(self):
        self.since("2026-09-01", "%s 2026-10-03 4" % self.zod, "%s 2026-11-30" % self.pnpm)
        self.assertEqual(sorted(self.idle()), sorted([(self.zod, 4, "2026-10-03"), (self.release, 0, "")]))  # not since October, and never

    def test_nothing_is_judged_before_there_is_a_month_to_judge_by(self):
        self.since("2026-11-20")  # counting began 17 days ago
        self.assertEqual(self.idle(), [])
        self.assertEqual(sorted(self.idle("2026-12-21")), sorted([(self.zod, 0, ""), (self.pnpm, 0, ""), (self.release, 0, "")]))

    def test_a_young_entry_a_changed_one_and_a_blocked_one_are_not_candidates(self):
        self.since("2026-09-01")
        young = self.add("Use the new router in src/web.", "--path", "src/web/**", "--when", "2026-12-01")
        self.assertEqual(self.nsit("update", self.pnpm, "--why", "The lockfile is pnpm's.", today="2026-12-01")[0], 0)
        self.assertEqual(self.nsit("update", self.zod, "--breaks-path", "src/api/generated/**", "--block", today="2026-09-02")[0], 0)
        self.assertEqual(self.nsit("retire", self.release, "--why", "Releases are automatic now.")[0], 0)
        self.assertEqual(self.idle(), [])
        self.assertNotIn(young, [entry_id for entry_id, _count, _last in self.idle()])

    def test_tidy_lists_them_as_candidates_and_retires_nothing(self):
        self.since("2026-09-01", "%s 2026-10-03 4" % self.zod, "%s 2026-12-01" % self.pnpm)
        code, out, err = self.nsit("tidy", env=dict(self.env, NSIT_PLUGIN_DATA=self.data), today="2026-12-07")
        self.assertEqual((code, err), (0, ""))
        self.assertIn('  entry `%s` last came up on 2026-10-03 (4 times in all): "Validate every handler\'s input with zod.". A candidate to retire: propose it to the person, they decide\n' % self.zod, out)
        self.assertIn("  entry `%s` has never come up since counting began on 2026-09-01 (written 2026-09-01):" % self.release, out)
        self.assertNotIn("entry `%s` last came up" % self.pnpm, out)
        self.assertNotIn(self.cents, out)  # for everywhere: not judged
        self.assertIn("An entry that has not come up for a month is a candidate only: propose retiring it", out)
        for entry_id in (self.zod, self.release):
            self.assertIn("status: active\n", self.read(entry_id))

    def test_tidy_without_the_notes_says_nothing_about_use(self):
        self.since("2026-09-01")
        out = self.nsit("tidy", today="2026-12-07")[1]  # a terminal outside Claude Code: the data folder is not known there
        self.assertNotIn("come up", out)

    def test_the_index_says_so_in_one_line(self):
        self.since("2026-09-01", "%s 2026-12-01" % self.pnpm)
        index = self.starts(today="2026-12-07")
        self.assertIn("## Needs attention\n- 2 scoped entries have not come up for a month or more. `nsit tidy` lists them. Propose to the person which could be retired; retire none on your own.\n", index)
        self.since("2026-09-01", "%s 2026-12-01" % self.pnpm, "%s 2026-12-02" % self.zod, "%s 2026-12-03" % self.release)
        self.assertNotIn("have not come up", self.starts(today="2026-12-07"))

    def test_the_session_passes_the_data_folder_on_to_nsit(self):
        env_file = self.write("env-file", "")
        self.hook_env["CLAUDE_ENV_FILE"] = env_file
        self.starts()
        with open(env_file, encoding="utf-8") as handle:
            text = handle.read()
        self.assertRegex(text, r"export NSIT_PLUGIN_DATA='?%s'?\n" % re.escape(self.data))
        self.assertIn("export NSIT_PROJECT_DIR=", text)


class WordingTest(unittest.TestCase):
    def test_a_candidate_in_words(self):
        entry = Entry(id="x", rule="Validate input with zod.", why="W.", who="A", when="2026-09-01")
        self.assertEqual(usage.said(entry, 1, "2026-10-03", "2026-09-01"), 'entry `x` last came up on 2026-10-03 (1 time in all): "Validate input with zod."')
        self.assertEqual(usage.said(entry, 0, "", "2026-09-01"), 'entry `x` has never come up since counting began on 2026-09-01 (written 2026-09-01): "Validate input with zod."')


if __name__ == "__main__":
    unittest.main()
