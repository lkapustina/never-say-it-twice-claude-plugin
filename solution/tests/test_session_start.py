import io
import json
import os
import unittest

from helpers import GitCase, HookCase, ProjectCase, fake

from nsit import session_start
from nsit.store import Entry

TOKEN = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")


class SessionStartCase(ProjectCase):
    def start(self, stdin=None, env=None):
        """Run the hook the way Claude Code does. Returns what Claude would be shown."""
        out = io.StringIO()
        given = json.dumps({"session_id": "s1", "cwd": self.root, "hook_event_name": "SessionStart", "source": "startup"})
        code = session_start.run(given if stdin is None else stdin, env or {"CLAUDE_PROJECT_DIR": self.root}, out)
        self.assertEqual(code, 0)
        return out.getvalue()


class IndexTest(SessionStartCase):
    def test_an_empty_project_is_told_how_to_keep_things(self):
        text = self.start()
        self.assertTrue(text.startswith("# Project memory (never-say-it-twice)\n"))
        self.assertIn("Nothing is stored for this project yet.", text)
        self.assertIn("`never-say-it-twice:remember` skill", text)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".never-say-it-twice")))  # reading makes nothing

    def test_entries_come_back_with_why_who_when_and_until(self):
        self.add("Use pnpm, not npm.", "--why", "The lockfile is pnpm's.", "--who", "Ada Example")
        self.add("Leave the pricing page alone.", "--why", "The redesign will replace it", "--who", "Anna (design)", "--path", "src/pricing/**", "--until", "the redesign branch is merged")
        text = self.start()
        self.assertIn("2 entries agreed in earlier sessions", text)
        self.assertIn("## Everywhere\n- Use pnpm, not npm. Why: The lockfile is pnpm's. (Ada Example, 2026-12-06; id: use-pnpm-not-npm)", text)
        self.assertIn(
            "- [paths: src/pricing/**] Leave the pricing page alone. Why: The redesign will replace it. "
            "Until: the redesign branch is merged. (Anna (design), 2026-12-06; id: leave-pricing-page-alone)",
            text,
        )
        self.assertLess(text.index("## Everywhere"), text.index("## Only where stated"))

    def test_ended_entries_stay_out(self):
        old = self.add("Deploys go out on Tuesdays.")
        self.nsit("supersede", old, "--rule", "Deploys go out on Thursdays.", "--why", "Planning moved.")
        gone = self.add("Freeze the API.")
        self.nsit("retire", gone, "--why", "The freeze is over.")
        text = self.start()
        self.assertIn("1 entry agreed", text)
        self.assertIn("Thursdays", text)
        self.assertNotIn("Tuesdays", text)
        self.assertNotIn("Freeze", text)

    def test_it_is_plain_text_under_the_cap_of_claude_code(self):
        for number in range(120):
            self.store.save(
                Entry(id="rule-%03d" % number, rule="Rule number %d about module %d." % (number, number), why="Reason %d, spelled out at some length." % number, who="Ada Example", when="2026-11-%02d" % (number % 28 + 1), source="chat")
            )
        text = self.start()
        self.assertLessEqual(len(text), session_start.BUDGET)
        self.assertNotEqual(text.lstrip()[:1], "{")  # Claude Code would read that as JSON
        self.assertEqual(text.count("\n- "), 120)  # all of them, in few words
        self.assertIn(session_start.SHORT_ALL, text)
        self.assertIn("\n- Rule number 7 about module 7. (id: rule-007)\n", text)
        self.assertNotIn("Reason 7,", text)
        self.assertIn("## Keeping the memory", text)
        self.assertIn('"Marta wants handlers to return plain dicts", "Oleg asked us to keep the v1 endpoints" and "Anna prefers one commit per PR" are entries, with that person as who.', text)

    def many(self, everywhere, scoped):
        """Entries of a realistic length: a rule of about 100 characters and a reason of about 110."""
        made = []
        for number in range(everywhere + scoped):
            made.append(
                Entry(
                    id="entry-%03d" % number,
                    rule="Rule %03d: never change the public interface of module %03d without a second reviewer from the team." % (number, number),
                    why="Reason %03d: the last incident came from a change nobody else had looked at, and it took a day." % number,
                    who="Ada Example", when="2026-11-%02d" % (number % 28 + 1), source="chat",
                    paths=["src/module-%03d/**" % number] if number >= everywhere else [],
                )
            )
        return made

    def test_as_long_as_they_fit_entries_are_listed_in_full(self):
        text = session_start.render(self.many(6, 10), [], [])
        self.assertEqual(text.count(" Why: Reason "), 16)
        self.assertNotIn("in few words", text)
        self.assertNotIn("not listed here", text)

    def test_room_is_saved_on_the_scoped_entries_first(self):
        text = session_start.render(self.many(8, 30), [], [])
        self.assertLessEqual(len(text), session_start.BUDGET)
        self.assertIn(session_start.SHORT_SCOPED, text)
        self.assertEqual(text.count(" Why: Reason "), 8)  # the ones for everywhere keep their reason: they come up nowhere else
        self.assertEqual(text.count("\n- "), 38)
        self.assertIn("\n- [paths: src/module-020/**] Rule 020: never change the public interface of module 020 without a second reviewer from the team. (id: entry-020)\n", text)

    def test_then_on_all_and_only_then_are_entries_left_out_scoped_ones_first(self):
        text = session_start.render(self.many(20, 30), [], [])
        self.assertLessEqual(len(text), session_start.BUDGET)
        self.assertIn(session_start.SHORT_ALL, text)
        self.assertEqual(text.count("\n- "), 50)
        text = session_start.render(self.many(40, 110), [], [])
        self.assertLessEqual(len(text), session_start.BUDGET)
        listed = text.count("\n- ")
        self.assertGreater(listed, 40)  # every entry for everywhere, and as many scoped ones as fit
        self.assertEqual(text.count("\n- Rule "), 40)
        self.assertIn("%d more entries are not listed here, 0 of them for everywhere: there are more entries than fit. `nsit list` shows all." % (150 - listed), text)
        self.assertIn("A scoped entry is still given to you in full the first time you touch what it is about.", text)
        self.assertIn("`nsit tidy` shows what can go", text)
        text = session_start.render(self.many(150, 0), [], [])
        self.assertLessEqual(len(text), session_start.BUDGET)
        listed = text.count("\n- ")
        self.assertIn("%d more entries are not listed here, %d of them for everywhere" % (150 - listed, 150 - listed), text)

    def test_a_blocked_entry_comes_first_and_says_so_in_few_words_too(self):
        entries = self.many(20, 30)
        entries[45].breaks_paths, entries[45].block = ["src/module-045/**"], "on"
        text = session_start.render(entries, [], [])
        self.assertIn(" BLOCKED: changing `src/module-045/**` is denied by the plugin. (id: entry-045)", text)
        self.assertLess(text.index("id: entry-045"), text.index("id: entry-049"))

    def test_it_says_how_nsit_has_to_be_run(self):
        text = self.start()
        self.assertIn("Run every `nsit` command as one Bash call on its own, with nothing chained before or after it (`&&`, `;`, a pipe): only then is it let through.", text)

    def test_newest_first(self):
        self.store.save(Entry(id="old", rule="Old rule.", why="W.", who="A", when="2026-01-01", source="chat"))
        self.store.save(Entry(id="new", rule="New rule.", why="W.", who="A", when="2026-12-01", source="chat"))
        text = self.start()
        self.assertLess(text.index("New rule."), text.index("Old rule."))


class GuardTest(SessionStartCase):
    def test_an_entry_that_holds_a_secret_is_not_shown(self):
        self.add("Use pnpm.")
        self.write(
            ".never-say-it-twice/entries/by-hand.md",
            '---\nid: by-hand\nstatus: active\nrule: "Deploy with %s"\nwhy: "w"\nwho: "a"\nwhen: 2026-12-06\napplies: everywhere\n---\n' % TOKEN,
        )
        text = self.start()
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("Deploy with", text)
        self.assertIn("Not shown: by-hand.md looks like it holds a secret (", text)
        self.assertIn("Use pnpm.", text)

    def test_an_entry_that_repeats_an_env_value_is_not_shown(self):
        self.write(".env", "ADMIN_PASSWORD=correct-horse\n")
        self.write(
            ".never-say-it-twice/entries/by-hand.md",
            '---\nid: by-hand\nstatus: active\nrule: "Log in with correct-horse"\nwhy: "w"\nwho: "a"\nwhen: 2026-12-06\napplies: everywhere\n---\n',
        )
        text = self.start()
        self.assertNotIn("correct-horse", text)
        self.assertIn("the value of ADMIN_PASSWORD from .env", text)

    def test_files_that_cannot_be_read_are_named(self):
        self.write(".never-say-it-twice/entries/broken.md", "no header\n")
        self.assertIn("- Not loaded: broken.md does not start with a '---' line. Tell the person.", self.start())


class RunTest(SessionStartCase):
    def test_the_project_folder_comes_from_claude_code(self):
        self.add("Use pnpm.")
        elsewhere = os.path.join(self.root, "elsewhere")
        os.makedirs(elsewhere)
        given = json.dumps({"cwd": elsewhere, "source": "resume"})
        self.assertIn("Use pnpm.", self.start(stdin=given))
        self.assertIn("Use pnpm.", self.start(stdin=json.dumps({"cwd": self.root}), env={}))  # or from the input

    def test_odd_input_does_not_stop_the_session(self):
        self.add("Use pnpm.")
        for stdin in ("", "not json", "[1, 2]", '{"cwd": 5}', '{"cwd": "/no/such/folder"}'):
            self.assertIn("Use pnpm.", self.start(stdin=stdin))

    def test_the_root_is_passed_on_to_later_commands(self):
        env_file = os.path.join(self.root, "session-env.sh")
        with open(env_file, "w") as handle:
            handle.write("export OTHER=1")  # no newline at the end
        env = {"CLAUDE_PROJECT_DIR": self.root, "CLAUDE_ENV_FILE": env_file}
        self.start(env=env)
        self.start(env=env)  # a resume or a compaction runs the hook again
        with open(env_file) as handle:
            self.assertEqual(handle.read(), "export OTHER=1\nexport NSIT_PROJECT_DIR=%s\n" % self.root)

    def test_a_root_with_odd_characters_is_quoted(self):
        odd = os.path.join(self.root, "it's a $project")
        os.makedirs(odd)
        env_file = os.path.join(self.root, "session-env.sh")
        self.start(env={"CLAUDE_PROJECT_DIR": odd, "CLAUDE_ENV_FILE": env_file})
        with open(env_file) as handle:
            self.assertEqual(handle.read(), "export NSIT_PROJECT_DIR='%s'\n" % odd.replace("'", "'\"'\"'"))


class EndingTest(HookCase):
    def test_an_entry_whose_day_has_passed_is_ended_and_reported_in_that_session(self):
        gone = self.add("No deploys.", "--why", "The audit is running.", "--who", "Marta", "--command", "npm run deploy", "--until", "2026-12-06")
        self.add("Use pnpm.")
        text = self.starts(today="2026-12-06")  # it holds through its day
        self.assertIn("- [commands: npm run deploy] No deploys. Why: The audit is running. Until: 2026-12-06. The plugin ends it then. (Marta, 2026-12-06; id: no-deploys)", text)
        self.assertNotIn("## Ended", text)
        text = self.starts(today="2026-12-07")
        self.assertIn("1 entry agreed in earlier sessions", text)
        self.assertNotIn("[commands: npm run deploy]", text)
        self.assertIn(
            "## Ended at the start of this session\n"
            "The plugin ended what is listed here, because its \"Until\" was reached. It no longer applies: do not follow it. "
            "Tell the person in one line. If it should still hold, add it again with a new end.\n"
            '- "No deploys." Ended because its end date, 2026-12-06, has passed. (Marta, 2026-12-06; id: no-deploys)\n',
            text,
        )
        self.assertLess(text.index("## Everywhere"), text.index("## Ended at the start"))
        self.assertLess(text.index("## Ended at the start"), text.index("## Keeping the memory"))
        entry = self.store.get(gone)
        self.assertEqual((entry.status, entry.ended, entry.ended_why), ("expired", "2026-12-07", "Ended by the plugin: its end date, 2026-12-06, has passed."))
        self.assertEqual(self.files(), ["no-deploys.md", "use-pnpm.md"])
        later = self.starts(today="2026-12-08")  # the next session does not bring it up again
        self.assertNotIn("No deploys.", later)
        self.assertNotIn("## Ended", later)

    def test_a_path_condition_is_checked_at_session_start(self):
        self.write("src/legacy/old.js", "old\n")
        self.add("Keep the legacy API working.", "--path", "src/api/**", "--until-gone", "src/legacy")
        self.assertIn("Until: src/legacy is gone. The plugin ends it then.", self.starts())
        os.remove(self.path("src/legacy/old.js"))
        os.rmdir(self.path("src/legacy"))
        text = self.starts()
        self.assertIn('- "Keep the legacy API working." Ended because src/legacy is gone. (tester, 2026-12-06; id: keep-legacy-api-working)', text)
        self.assertEqual(self.store.get("keep-legacy-api-working").status, "expired")

    def test_an_ended_entry_no_longer_comes_up_when_its_files_are_touched(self):
        self.write("src/api/users.js", "x\n")
        self.add("Freeze the API.", "--path", "src/api/**", "--until", "2026-12-06")
        self.starts(today="2026-12-07")
        self.assertEqual(self.before("Read", file_path=self.path("src/api/users.js")), {})

    def test_an_entry_in_words_stays(self):
        self.add("Leave the pricing page alone.", "--path", "src/pricing/**", "--until", "the redesign branch is merged")
        text = self.starts(today="2030-01-01")
        self.assertIn("Until: the redesign branch is merged. (tester", text)
        self.assertNotIn("The plugin ends it then.", text)
        self.assertNotIn("## Ended", text)

    def test_a_file_that_cannot_be_ended_is_left_out_and_named(self):
        self.write(".never-say-it-twice/entries/by-hand.md", '---\nstatus: active\nrule: "Freeze the API."\nwhen: 2026-12-01\nuntil: "2026-12-05"\n---\n')
        text = self.starts(today="2026-12-07")
        self.assertIn("Nothing is stored for this project yet.", text)
        self.assertIn('- `by-hand` has reached its "Until" (its end date, 2026-12-05, has passed) and no longer applies, but its file could not be changed (', text)
        self.assertIn("status: active", self.read("by-hand"))

    def test_a_fault_while_ending_leaves_the_index_as_it_was(self):
        from nsit import session_start, until

        self.add("No deploys.", "--command", "npm run deploy", "--until", "2026-12-06")

        def broken(*_arguments):
            raise RuntimeError("boom")

        for module, name in ((until, "end_reached"), (session_start.stale, "look")):
            real = getattr(module, name)
            setattr(module, name, broken)
            self.addCleanup(setattr, module, name, real)
        text = self.starts(today="2026-12-07")
        self.assertIn("[commands: npm run deploy] No deploys.", text)
        self.assertEqual(self.store.get("no-deploys").status, "active")


class GitEndingTest(GitCase):
    def test_a_merged_branch_ends_the_entry(self):
        self.branch_with_work("redesign")
        code, out, err = self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--path", "src/web/**", "--until-branch", "redesign")
        self.assertEqual(code, 0, err)
        self.assertIn("Until: the branch redesign is merged or gone. The plugin ends it then.", self.starts())
        self.git("merge", "-q", "--no-ff", "redesign", "-m", "merge redesign")
        text = self.starts()
        self.assertIn('- "Leave the pricing page alone." Ended because the branch redesign is merged into main. (tester, 2026-12-06; id: leave-pricing-page-alone)', text)
        self.assertNotIn("[paths: src/web/**]", text)

    def test_without_git_the_entry_stays(self):
        self.branch_with_work("redesign")
        self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--path", "src/web/**", "--until-branch", "redesign")
        self.git("merge", "-q", "--no-ff", "redesign", "-m", "merge redesign")
        self.hook_env["PATH"] = ""
        text = self.starts()
        self.assertIn("[paths: src/web/**] Leave the pricing page alone.", text)
        self.assertNotIn("## Ended", text)


class StaleTest(GitCase):
    def setUp(self):
        GitCase.setUp(self)
        self.add("Every file in src/api starts with an owner line.", "--why", "Marta wants to see who owns what.", "--path", "src/api/**")
        self.add("Format dates with the helper.", "--path", "src/web/**")
        self.write("CLAUDE.md", "# Project\n\nThe API lives in `src/api/`; start with `src/api/users.js`.\n")
        self.commit("entries and claude.md")

    def test_nothing_is_marked_while_the_files_are_there(self):
        text = self.starts()
        self.assertNotIn("Stale", text)
        self.assertNotIn("## Needs attention", text)

    def test_a_folder_renamed_with_git_mv_is_marked_in_the_next_session(self):
        self.git("mv", "src/api", "src/http")
        self.commit("rename api to http")
        text = self.starts()
        self.assertIn(
            "- [paths: src/api/**] Every file in src/api starts with an owner line. Why: Marta wants to see who owns what. "
            '(tester, 2026-12-06; id: every-file-src-api-starts-owner) Stale: see "Needs attention".\n',
            text,
        )
        self.assertIn(
            "## Needs attention\n"
            "- Stale: these entries are about paths that match no file any more. For each, give the entry the paths its files "
            "have now with `nsit update <id> --path '...'` (the scope you pass replaces the old one, so repeat what should stay), "
            "or end it with `nsit retire <id> --why '...'` if the rule has no place any more. Tell the person which you did.\n"
            "  - `every-file-src-api-starts-owner`: `src/api/**` (git shows it moved to `src/http`)\n"
            "- `CLAUDE.md` names paths that are no longer there: `src/api` (git shows it moved to `src/http`), "
            "`src/api/users.js` (git shows it moved to `src/http/users.js`). Put them right in that file with the Edit tool (the new place, "
            "or remove the line if it has no place any more) and tell the person in one line; the plugin never changes that file.\n",
            text,
        )
        self.assertIn("- [paths: src/web/**] Format dates with the helper. Why: The person said so in the first session. (tester, 2026-12-06; id: format-dates-helper)\n", text)
        with open(self.path("CLAUDE.md"), encoding="utf-8") as handle:
            self.assertIn("`src/api/`", handle.read())  # the plugin never edits it
        self.assertEqual(self.store.get("every-file-src-api-starts-owner").paths, ["src/api/**"])  # nor the entry

    def test_once_the_entry_has_its_new_paths_the_mark_is_gone(self):
        self.git("mv", "src/api", "src/http")
        self.commit("rename api to http")
        self.assertEqual(self.nsit("update", "every-file-src-api-starts-owner", "--path", "src/http/**")[0], 0)
        text = self.starts()
        self.assertNotIn("Stale", text)
        self.assertIn("[paths: src/http/**]", text)

    def test_giving_the_dead_path_again_does_not_hide_it(self):
        self.git("rm", "-q", "-r", "src/api")
        self.commit("drop the api")
        self.assertEqual(self.nsit("update", "every-file-src-api-starts-owner", "--path", "src/api/**", "--path", "src/web/**")[0], 0)
        self.assertEqual(self.store.get("every-file-src-api-starts-owner").paths_to_come, [])
        self.assertIn("  - `every-file-src-api-starts-owner`: `src/api/**`\n", self.starts())

    def test_many_stale_entries_are_counted_not_listed(self):
        for number in range(9):
            self.write("old%d/file.txt" % number, "x\n")
            self.store.save(Entry(id="rule-%d" % number, rule="Rule number %d." % number, why="W.", who="Ada", when="2026-12-01", source="chat", paths=["old%d/**" % number]))
        self.commit("more")
        self.git("rm", "-q", "-r", *["old%d" % number for number in range(9)])
        self.commit("drop them")
        for number in range(3):
            self.store.save(Entry(id="typo-%d" % number, rule="Typo %d." % number, why="W.", who="Ada", when="2026-12-01", source="chat", paths=["nowhere%d/**" % number]))
        text = self.starts()
        self.assertEqual(text.count("- Stale: "), 1)
        self.assertEqual(text.count("\n  - `"), 10)
        self.assertIn("  - `rule-8`: `old8/**`\n", text)
        self.assertIn("  - and 2 more: `nsit list` shows every entry\n", text)
        self.assertIn("  - `typo-0`: `nowhere0/**` (git has never had a file there)\n", text)
        self.assertEqual(text.count('Stale: see "Needs attention".'), 12)
        self.assertLessEqual(len(text), 9000)


if __name__ == "__main__":
    unittest.main()
