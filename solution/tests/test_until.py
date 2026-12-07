"""An entry ends by itself when its day has passed or its condition is met, and keeps its file."""
import unittest

from helpers import TODAY, GitCase, ProjectCase, fake

from nsit import gitlocal, until
from nsit.store import Entry, parse_check, parse_entry


def entry(**fields):
    values = dict(id="leave-pricing-alone", rule="Leave the pricing page alone.", why="The redesign will replace it.", who="Anna", when="2026-12-01", source="chat")
    values.update(fields)
    return Entry(**values)


class DayTest(unittest.TestCase):
    def test_a_day_and_nothing_else_is_a_day(self):
        self.assertEqual(until.day_of("2026-12-11"), "2026-12-11")
        self.assertEqual(until.day_of(" 2026-12-11. "), "2026-12-11")
        for text in ("", "Friday", "the release on 2026-12-20", "2026-02-30", "2026-12-11 or the merge"):
            self.assertEqual(until.day_of(text), "", text)

    def test_a_day_among_other_words_is_pointed_out_not_acted_on(self):
        self.assertEqual(until.day_inside("the release on 2026-12-20"), "2026-12-20")
        self.assertEqual(until.day_inside("2026-12-20"), "")
        self.assertEqual(until.day_inside("the client signs off"), "")

    def test_weekday(self):
        self.assertEqual(until.weekday("2026-12-11"), "Friday")
        self.assertEqual(until.weekday("2026-12-07"), "Monday")


class ReachedTest(ProjectCase):
    def test_an_entry_holds_through_its_day_and_ends_after_it(self):
        one = entry(until="2026-12-11")
        self.assertEqual(until.reached(one, self.root, self.env, "2026-12-10"), "")
        self.assertEqual(until.reached(one, self.root, self.env, "2026-12-11"), "")
        self.assertEqual(until.reached(one, self.root, self.env, "2026-12-12"), "its end date, 2026-12-11, has passed")

    def test_words_are_never_acted_on(self):
        for text in ("the redesign branch is merged", "the release on 2026-12-01", "Friday", ""):
            self.assertEqual(until.reached(entry(until=text), self.root, self.env, "2030-01-01"), "", text)
            self.assertFalse(until.ends_by_itself(entry(until=text)))

    def test_a_path_that_appears(self):
        one = entry(until="the new docs are in", until_check="path docs/api-v2.md")
        self.assertTrue(until.ends_by_itself(one))
        self.assertEqual(until.reached(one, self.root, self.env, TODAY), "")
        self.write("docs/api-v2.md", "# v2\n")
        self.assertEqual(until.reached(one, self.root, self.env, TODAY), "docs/api-v2.md exists")

    def test_a_path_that_goes(self):
        self.write("src/legacy/old.js", "old\n")
        one = entry(until_check="gone src/legacy")
        self.assertEqual(until.reached(one, self.root, self.env, TODAY), "")
        self.assertEqual(until.check_met(parse_check(one.until_check), self.root, self.env), (False, "src/legacy is still there"))
        import shutil

        shutil.rmtree(self.root + "/src/legacy")
        self.assertEqual(until.reached(one, self.root, self.env, TODAY), "src/legacy is gone")

    def test_a_check_never_looks_outside_the_project(self):
        for text in ("path /etc/passwd", "path ../other/file", "gone ~/notes.md", "path a/../../b", "branch -delete", "branch a..b", "tag ", "push origin", "path"):
            self.assertIsNone(parse_check(text), text)
            self.assertEqual(until.reached(entry(until_check=text), self.root, self.env, TODAY), "", text)

    def test_checks_as_words(self):
        self.assertEqual(until.in_words("branch", "redesign"), "the branch redesign is merged or gone")
        self.assertEqual(until.in_words("tag", "v2.0"), "the tag v2.0 exists")
        self.assertEqual(until.in_words("path", "docs/api-v2.md"), "docs/api-v2.md exists")
        self.assertEqual(until.in_words("gone", "src/legacy"), "src/legacy is gone")


class EndTest(ProjectCase):
    def test_an_ended_entry_keeps_its_file_with_status_day_and_reason(self):
        self.store.save(entry(until="2026-12-05", paths=["src/pricing/**"]))
        self.store.save(entry(id="use-pnpm", rule="Use pnpm.", until=""))
        done = until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07")
        self.assertEqual([(item.entry.id, item.reason, item.problem) for item in done], [("leave-pricing-alone", "its end date, 2026-12-05, has passed", "")])
        self.assertEqual(self.files(), ["leave-pricing-alone.md", "use-pnpm.md"])
        stored, problems = parse_entry(self.read("leave-pricing-alone"))
        self.assertEqual(problems, [])
        self.assertEqual((stored.status, stored.ended, stored.ended_why), ("expired", "2026-12-07", "Ended by the plugin: its end date, 2026-12-05, has passed."))
        self.assertEqual((stored.rule, stored.why, stored.who, stored.when, stored.paths, stored.until), ("Leave the pricing page alone.", "The redesign will replace it.", "Anna", "2026-12-01", ["src/pricing/**"], "2026-12-05"))
        self.assertEqual(self.store.get("use-pnpm").status, "active")
        self.assertEqual(until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07"), [])  # once

    def test_only_active_entries_are_looked_at(self):
        self.store.save(entry(status="retired", ended="2026-12-02", ended_why="Dropped.", until="2026-12-05"))
        self.assertEqual(until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07"), [])
        self.assertEqual(self.store.get("leave-pricing-alone").ended_why, "Dropped.")

    def test_a_file_that_cannot_be_written_again_is_reported_and_left(self):
        text = '---\nstatus: active\nrule: "Freeze the API."\nwhen: 2026-12-01\nuntil: "2026-12-05"\n---\n'
        self.write(".never-say-it-twice/entries/by-hand.md", text)
        (item,) = until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07")
        self.assertEqual((item.entry.id, item.reason), ("by-hand", "its end date, 2026-12-05, has passed"))
        self.assertIn("'why' is empty", item.problem)
        self.assertEqual(self.read("by-hand"), text)

    def test_a_file_that_holds_a_secret_is_never_written_again(self):
        token = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")
        text = '---\nstatus: active\nrule: "Deploy with %s"\nwhy: "w"\nwho: "a"\nwhen: 2026-12-01\nuntil: "2026-12-05"\n---\n' % token
        self.write(".never-say-it-twice/entries/by-hand.md", text)
        self.assertEqual(until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07"), [])
        self.assertEqual(self.read("by-hand"), text)


class GitCheckTest(GitCase):
    def check(self, text):
        return until.check_met(parse_check(text), self.root, self.hook_env)

    def recorded(self, name):
        return "branch %s @%s" % (name, gitlocal.commit_of(self.root, self.hook_env, name))

    def test_a_branch_that_is_still_open(self):
        self.branch_with_work("redesign")
        self.assertRegex(self.recorded("redesign"), r"^branch redesign @[0-9a-f]{12}$")
        self.assertEqual(self.check(self.recorded("redesign")), (False, "the branch redesign is not merged"))

    def test_a_branch_merged_into_main(self):
        self.branch_with_work("redesign")
        check = self.recorded("redesign")
        self.git("merge", "-q", "--no-ff", "redesign", "-m", "merge redesign")
        self.assertEqual(self.check(check), (True, "the branch redesign is merged into main"))
        self.git("branch", "-d", "redesign")  # merged and deleted: still known as merged
        self.assertEqual(self.check(check), (True, "the branch redesign is merged into main"))

    def test_a_branch_that_was_squashed_and_deleted_counts_as_gone(self):
        self.branch_with_work("redesign")
        check = self.recorded("redesign")
        self.git("merge", "-q", "--squash", "redesign")
        self.git("commit", "-q", "-m", "redesign, squashed")
        self.assertEqual(self.check(check), (False, "the branch redesign is not merged"))  # git cannot see a squash
        self.git("branch", "-D", "redesign")
        self.assertEqual(self.check(check), (True, "the branch redesign is gone"))

    def test_a_copy_of_the_repository_that_never_had_the_branch_cannot_tell(self):
        met, found = self.check("branch redesign @0123456789ab")
        self.assertIsNone(met)
        self.assertIn("git cannot tell", found)
        one = entry(until_check="branch redesign @0123456789ab")
        self.store.save(one)
        self.assertEqual(until.end_reached(self.store, self.store.load()[0], self.hook_env, TODAY), [])
        self.assertEqual(self.store.get(one.id).status, "active")

    def test_a_branch_check_written_by_hand_has_no_commit_and_ends_when_the_branch_is_not_there(self):
        self.assertEqual(self.check("branch redesign"), (True, "the branch redesign is gone"))

    def test_the_main_branch_itself_is_never_merged(self):
        self.assertEqual(self.check("branch main"), (False, "the branch main is not merged"))

    def test_a_remote_branch_counts_too(self):
        self.branch_with_work("redesign")
        commit = self.git("rev-parse", "redesign")
        self.git("update-ref", "refs/remotes/origin/redesign", commit)
        self.git("branch", "-D", "redesign")
        self.assertEqual(self.check("branch redesign @" + commit[:12]), (False, "the branch redesign is not merged"))
        self.git("update-ref", "-d", "refs/remotes/origin/redesign")
        self.assertEqual(self.check("branch redesign @" + commit[:12]), (True, "the branch redesign is gone"))

    def test_a_tag(self):
        self.assertEqual(self.check("tag v2.0"), (False, "there is no tag v2.0"))
        self.git("tag", "v2.0")
        self.assertEqual(self.check("tag v2.0"), (True, "the tag v2.0 exists"))
        self.assertEqual(self.check("tag v2.*"), (True, "the tag v2.* exists"))
        self.assertEqual(self.check("tag v3.*"), (False, "there is no tag v3.*"))

    def test_without_git_nothing_ends(self):
        self.branch_with_work("redesign")
        check = self.recorded("redesign")
        self.git("merge", "-q", "--no-ff", "redesign", "-m", "merge redesign")
        no_git = dict(self.hook_env, PATH="")
        for text in (check, "tag v2.0"):
            met, _found = until.check_met(parse_check(text), self.root, no_git)
            self.assertIsNone(met, text)
        self.store.save(entry(until_check=check))
        self.assertEqual(until.end_reached(self.store, self.store.load()[0], no_git, TODAY), [])
        (item,) = until.end_reached(self.store, self.store.load()[0], self.hook_env, TODAY)
        self.assertEqual(item.reason, "the branch redesign is merged into main")
        self.assertEqual(self.store.get("leave-pricing-alone").ended_why, "Ended by the plugin: the branch redesign is merged into main.")


class NoRepositoryTest(ProjectCase):
    def test_outside_a_repository_git_checks_cannot_tell(self):
        for text in ("branch redesign @0123456789ab", "branch redesign", "tag v2.0"):
            met, _found = until.check_met(parse_check(text), self.root, self.env)
            self.assertIsNone(met, text)


class GitIsOnlyAskedLocallyTest(unittest.TestCase):
    def test_only_read_only_commands_are_run(self):
        self.assertEqual(sorted(gitlocal.LOCAL), ["cat-file", "diff", "for-each-ref", "log", "merge-base", "rev-parse", "symbolic-ref"])
        for command in ("fetch", "pull", "push", "clone", "ls-remote", "remote", "submodule", "commit", "checkout", "config"):
            self.assertEqual(gitlocal.run(".", {}, [command]), (None, ""), command)


class SaidTest(unittest.TestCase):
    def test_a_message_that_says_the_condition_has_happened(self):
        for condition, message in (
            ("the redesign branch is merged", "the redesign is merged"),
            ("the redesign branch is merged", "The redesign got merged yesterday, so go ahead."),
            ("the redesign branch is merged", "FYI we merged the redesign this morning."),
            ("the client signs off", "Good news: the client signed off."),
            ("v2 ships", "v2 shipped on Friday."),
            ("the audit is done", "The audit is done, you can deploy again."),
            ("the gateway validates requests", "The gateway validates requests now."),
        ):
            self.assertTrue(until.reads_as_happened(condition, message), message)

    def test_a_message_that_does_not(self):
        for condition, message in (
            ("the redesign branch is merged", "Is the redesign merged?"),
            ("the redesign branch is merged", "When the redesign is merged, update the pricing page."),
            ("the redesign branch is merged", "The redesign is not merged yet."),
            ("the redesign branch is merged", "The redesign isn't merged."),
            ("the redesign branch is merged", "Merge the redesign into main."),
            ("the redesign branch is merged", "Fix the failing test in the redesign."),
            ("the redesign branch is merged", "I merged the hotfix."),
            ("the client signs off", "We are still waiting for the client to sign off."),
            ("the audit is done", "Add a button to the header."),
            ("", "The redesign is merged."),
        ):
            self.assertFalse(until.reads_as_happened(condition, message), message)

    def test_only_active_entries_with_a_condition_in_words(self):
        entries = [
            entry(id="a", until="the redesign branch is merged"),
            entry(id="b", until="the redesign branch is merged", status="retired"),
            entry(id="c", until="2026-12-11"),
            entry(id="d", until=""),
            entry(id="e", until="the branch redesign is merged or gone", until_check="branch redesign"),
        ]
        self.assertEqual([one.id for one in until.said("The redesign is merged.", entries)], ["a", "e"])


if __name__ == "__main__":
    unittest.main()
