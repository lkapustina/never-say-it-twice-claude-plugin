"""A scoped entry comes up at the moment it applies: once per session, and again after a compaction."""
import datetime
import io
import json
import os
import time
import unittest

from helpers import HookCase, fake

from nsit import approve, nudge, pre_tool_use, recall, scope, shown, user_prompt

ZOD = "- [paths: src/api/**] Validate every handler's input with zod. Why: Two incidents came from unchecked input. Until: the gateway validates requests. (Marta, tech lead, 2026-12-06; id: validate-every-handlers-input-zod)"
PNPM = "- [commands: npm test] Run the tests with pnpm test, never npm test. Why: The lockfile is pnpm's. (tester, 2026-12-06; id: run-tests-pnpm-test-never-npm)"


class RecallCase(HookCase):
    def setUp(self):
        HookCase.setUp(self)
        self.zod = self.add(
            "Validate every handler's input with zod.", "--why", "Two incidents came from unchecked input.",
            "--who", "Marta, tech lead", "--path", "src/api/**", "--until", "the gateway validates requests",
        )
        self.pnpm = self.add("Run the tests with pnpm test, never npm test.", "--why", "The lockfile is pnpm's.", "--command", "npm test")
        self.everywhere = self.add("Money amounts are integer cents.")


class FileTest(RecallCase):
    def test_reading_a_matching_file_brings_the_entry_up_once(self):
        answer = self.before("Read", file_path=self.path("src/api/users.ts"))
        self.assertEqual(list(answer), ["additionalContext"])  # a note next to the result: nothing is stopped
        text = answer["additionalContext"]
        self.assertIn("this entry applies to `src/api/users.ts`", text)
        self.assertTrue(text.endswith("\n" + ZOD))  # the rule, why, until, who and when
        self.assertEqual(self.before("Read", file_path=self.path("src/api/orders.ts")), {})
        self.assertEqual(self.before("Edit", file_path=self.path("src/api/users.ts"), old_string="a", new_string="b"), {})

    def test_work_elsewhere_brings_nothing_up(self):
        self.assertEqual(self.before("Read", file_path=self.path("src/web/App.tsx")), {})
        self.assertEqual(self.before("Write", file_path=self.path("docs/api.md"), content="x"), {})
        self.assertEqual(self.before("Edit", file_path=self.path("src/apiv2/users.ts"), old_string="a", new_string="b"), {})
        self.assertEqual(self.before("Read", file_path="/etc/hosts"), {})
        self.assertEqual(self.before("Bash", command="ls src/web && pnpm test"), {})
        self.assertEqual(self.given_ids(), {})

    def test_a_change_brings_it_up_as_a_note_and_is_never_stopped(self):
        for number, (tool, tool_input) in enumerate((
            ("Write", {"file_path": self.path("src/api/orders.ts"), "content": "export {}"}),
            ("Edit", {"file_path": self.path("src/api/a.ts"), "old_string": "a", "new_string": "b"}),
            ("NotebookEdit", {"notebook_path": self.path("src/api/a.ipynb"), "new_source": "x"}),
        )):
            self.session = "session-%d" % number
            answer = self.before(tool, **tool_input)
            self.assertEqual(list(answer), ["additionalContext"], tool)
            self.assertIn(ZOD, answer["additionalContext"])
            self.assertEqual(self.before(tool, **tool_input), {})

    def test_a_search_in_the_folder_brings_it_up_too(self):
        for number, (tool, tool_input) in enumerate((
            ("Grep", {"pattern": "router", "path": self.path("src/api")}),
            ("Grep", {"pattern": "router", "glob": "src/api/**/*.ts"}),
            ("Glob", {"pattern": "src/api/**/*.ts"}),
            ("Glob", {"pattern": "*.ts", "path": self.path("src/api/v2")}),
        )):
            self.session = "session-%d" % number
            self.assertIn(ZOD, self.before(tool, **tool_input).get("additionalContext", ""), tool_input)
        self.session = "elsewhere"
        self.assertEqual(self.before("Grep", pattern="router"), {})
        self.assertEqual(self.before("Glob", pattern="**/*.ts"), {})
        self.assertEqual(self.before("Glob", pattern="src/web/**/*.ts"), {})

    def test_entries_for_everywhere_and_ended_entries_never_come_up_here(self):
        self.nsit("retire", self.zod, "--why", "The gateway validates now.")
        self.assertEqual(self.before("Read", file_path=self.path("src/api/users.ts")), {})
        self.assertEqual(self.before("Write", file_path=self.path("src/api/users.ts"), content="x"), {})

    def test_several_entries_come_in_one_go_and_no_more_than_a_handful(self):
        for number in range(7):
            self.add("API rule number %d holds." % number, "--path", "src/api/**", "--distinct-from", self.zod, *sum((["--distinct-from", "api-rule-number-%d-holds" % other] for other in range(number)), []))
        first = self.before("Read", file_path=self.path("src/api/users.ts"))["additionalContext"]
        self.assertIn("these entries apply to `src/api/users.ts`", first)
        self.assertEqual(first.count("\n- "), 5)
        second = self.before("Read", file_path=self.path("src/api/users.ts"))["additionalContext"]
        self.assertEqual(second.count("\n- "), 3)
        self.assertEqual(self.before("Read", file_path=self.path("src/api/users.ts")), {})

    def test_an_entry_that_holds_a_secret_is_not_given(self):
        token = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")
        self.write(
            ".never-say-it-twice/entries/by-hand.md",
            '---\nid: by-hand\nstatus: active\nrule: "Deploy with %s"\nwhy: "w"\nwho: "a"\nwhen: 2026-12-06\napplies: scoped\npaths: ["deploy/**"]\n---\n' % token,
        )
        self.assertEqual(self.before("Read", file_path=self.path("deploy/run.sh")), {})
        self.assertEqual(self.before("Write", file_path=self.path("deploy/run.sh"), content="x"), {})
        self.assertEqual(self.given_ids(), {})


class CommandTest(RecallCase):
    def test_a_matching_command_is_held_back_once(self):
        answer = self.before("Bash", command="cd web && npm test -- --watch")
        self.assertEqual(answer["permissionDecision"], "deny")
        reason = answer["permissionDecisionReason"]
        self.assertIn("Held back once", reason)
        self.assertIn("before the command runs", reason)
        self.assertIn("this entry applies to this command", reason)
        self.assertIn(PNPM, reason)
        self.assertIn("run it again unchanged and it will go through", reason)
        self.assertEqual(self.before("Bash", command="cd web && npm test -- --watch"), {})  # the second time it goes through
        self.assertEqual(self.before("Bash", command="npm test"), {})

    def test_other_commands_run_as_always(self):
        for command in ("pnpm test", "npm run build", "git commit -m 'npm test is gone'", "echo npm test", "ls"):
            self.assertEqual(self.before("Bash", command=command), {}, command)
        self.assertEqual(self.given_ids(), {})

    def test_a_command_that_names_a_file_gets_a_note_and_is_not_stopped(self):
        answer = self.before("Bash", command="cat src/api/users.ts | head -20")
        self.assertEqual(list(answer), ["additionalContext"])
        self.assertIn("applies to the files this command names", answer["additionalContext"])
        self.assertIn(ZOD, answer["additionalContext"])

    def test_both_at_once(self):
        answer = self.before("Bash", command="npm test src/api/users.test.ts")
        self.assertEqual(answer["permissionDecision"], "deny")
        self.assertIn("these entries apply to this command", answer["permissionDecisionReason"])
        self.assertIn(PNPM, answer["permissionDecisionReason"])
        self.assertIn(ZOD, answer["permissionDecisionReason"])

    def test_the_plugins_own_command_is_allowed_and_never_held_back(self):
        self.add("Check the memory before adding to it.", "--command", "nsit add")
        answer = self.before("Bash", command="nsit add --rule 'Never run npm test here.' --why 'x' --path 'src/api/**'")
        self.assertEqual(answer, {"permissionDecision": "allow", "permissionDecisionReason": approve.REASON})
        self.assertEqual(self.given_ids(), {})

    def test_nsit_inside_a_longer_line_gets_both_answers(self):
        answer = self.before("Bash", command="nsit list && npm test")
        self.assertEqual(answer["permissionDecision"], "deny")
        self.assertIn(PNPM, answer["permissionDecisionReason"])
        self.assertEqual(answer["additionalContext"], approve.ALONE)
        answer = self.before("Bash", command="nsit list | grep src/api/users.ts")
        self.assertEqual(list(answer), ["additionalContext"])
        self.assertTrue(answer["additionalContext"].startswith(approve.ALONE + "\n\nProject memory"))


class SentTogetherTest(RecallCase):
    """Claude can send several calls in one go; none of their answers has been read when the next is checked."""

    def setUp(self):
        RecallCase.setUp(self)
        self.same_turn = True
        self.usual = shown.MOMENT_SECONDS
        self.addCleanup(setattr, shown, "MOMENT_SECONDS", self.usual)
        shown.MOMENT_SECONDS = 60  # however slow this machine is, the calls below count as one go

    def test_the_same_command_twice_in_one_go_is_held_back_twice(self):
        self.assertIn(PNPM, self.before("Bash", command="npm test")["permissionDecisionReason"])
        second = self.before("Bash", command="npm test -- users")
        self.assertEqual(second, {"permissionDecision": "deny", "permissionDecisionReason": recall.TOGETHER % self.pnpm})
        self.assertNotIn("Run the tests with pnpm", second["permissionDecisionReason"])  # the entry itself is given once
        self.assertEqual(self.before("Bash", command="pnpm test"), {})
        self.assertEqual(self.before("Bash", command="cat src/web/App.tsx"), {})
        self.later()
        self.assertEqual(self.before("Bash", command="npm test"), {})

    def test_files_in_one_go_get_the_note_once_and_are_never_stopped(self):
        self.assertIn(ZOD, self.before("Write", file_path=self.path("src/api/orders.ts"), content="x")["additionalContext"])
        self.assertEqual(self.before("Write", file_path=self.path("src/api/orders.test.ts"), content="x"), {})
        self.assertEqual(self.before("Edit", file_path=self.path("src/api/users.ts"), old_string="a", new_string="b"), {})

    def test_a_moment_is_shorter_than_claude_needs_to_answer(self):
        self.assertLessEqual(self.usual, 0.5)
        shown.MOMENT_SECONDS = self.usual
        self.assertIn(PNPM, self.before("Bash", command="npm test")["permissionDecisionReason"])
        ago = time.time() - 1.0  # Claude read the answer and runs the command again a second later
        os.utime(os.path.join(self.data, "sessions", self.session + ".last"), (ago, ago))
        self.assertEqual(self.before("Bash", command="npm test"), {})


class OncePerSessionTest(RecallCase):
    def read(self):
        return bool(self.before("Read", file_path=self.path("src/api/users.ts")))

    def test_another_session_is_given_it_again(self):
        self.assertTrue(self.read())
        self.assertFalse(self.read())
        self.session = "another-session"
        self.assertTrue(self.read())

    def test_after_a_compaction_or_a_clear_it_comes_up_again(self):
        for source, again in (("compact", True), ("clear", True), ("startup", True), ("resume", False), ("fork", False)):
            self.session = "session-" + source
            self.assertTrue(self.read())
            self.assertFalse(self.read())
            self.assertIn("Validate every handler's input with zod.", self.starts(source))  # the index, as at every start
            self.assertEqual(self.read(), again, source)

    def test_a_subagent_is_given_it_too(self):
        self.assertTrue(self.read())
        self.assertTrue(self.before("Read", file_path=self.path("src/api/users.ts"), agent_id="agent-7"))
        self.assertFalse(self.before("Read", file_path=self.path("src/api/users.ts"), agent_id="agent-7"))

    def test_what_is_kept_about_the_session_is_ids_outside_the_project(self):
        before = sorted(os.listdir(self.root))
        store_before = sorted(os.listdir(os.path.join(self.root, ".never-say-it-twice")))
        self.read()
        self.before("Bash", command="npm test")
        self.assertEqual(self.given_ids(), {self.session + ".ids": self.zod + "\n" + self.pnpm + "\n"})
        self.assertEqual(sorted(os.listdir(self.root)), before)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, ".never-say-it-twice"))), store_before)


class FailOpenTest(RecallCase):
    def test_with_no_place_to_keep_the_list_nothing_is_given_or_stopped(self):
        a_file = self.write("a-file", "x")
        self.hook_env.update({"CLAUDE_PLUGIN_DATA": a_file, "TMPDIR": a_file})
        for _attempt in range(2):
            self.assertEqual(self.before("Read", file_path=self.path("src/api/users.ts")), {})
            self.assertEqual(self.before("Write", file_path=self.path("src/api/users.ts"), content="x"), {})
            self.assertEqual(self.before("Bash", command="npm test"), {})
        self.assertEqual(self.before("Bash", command="nsit list")["permissionDecision"], "allow")

    @unittest.skipIf(hasattr(os, "getuid") and os.getuid() == 0, "root can write anywhere")
    def test_a_list_that_cannot_be_written_never_holds_a_call_back(self):
        self.assertTrue(self.before("Read", file_path=self.path("src/api/users.ts")))
        folder = os.path.join(self.data, "sessions")
        os.chmod(os.path.join(folder, self.session + ".ids"), 0o400)
        os.chmod(folder, 0o700)
        for _attempt in range(2):
            self.assertEqual(self.before("Bash", command="npm test"), {})  # not noted as given, so not held back either

    def test_without_a_session_id_nothing_is_given_or_stopped(self):
        for session in ("", None, 5):
            self.session = session
            self.assertEqual(self.before("Write", file_path=self.path("src/api/users.ts"), content="x"), {})
            self.assertEqual(self.before("Bash", command="npm test"), {})

    def test_odd_input_is_answered_with_nothing(self):
        out = io.StringIO()
        for stdin in (
            "", "not json", "[]", "{}",
            json.dumps({"tool_name": "Read"}),
            json.dumps({"tool_name": "Read", "tool_input": "src/api/users.ts"}),
            json.dumps({"tool_name": "Read", "tool_input": {"file_path": 5}, "session_id": "s", "cwd": self.root}),
            json.dumps({"tool_name": "Bash", "tool_input": {"command": ["npm", "test"]}, "session_id": "s", "cwd": self.root}),
            json.dumps({"tool_name": "WebFetch", "tool_input": {"url": "https://example.com/src/api"}, "session_id": "s", "cwd": self.root}),
            json.dumps({"tool_name": "Write", "tool_input": {"file_path": self.path("src/api/a.ts")}, "session_id": "s", "cwd": "/no/such/folder"}),
        ):
            self.assertEqual(pre_tool_use.run(stdin, {"PATH": "", "CLAUDE_PLUGIN_DATA": self.data}, out), 0)
        self.assertEqual(out.getvalue(), "")

    def test_broken_entry_files_do_not_stop_the_others(self):
        self.write(".never-say-it-twice/entries/broken.md", "no header\n")
        self.write(".never-say-it-twice/entries/odd-scope.md", '---\nstatus: active\nrule: "Odd."\nwhy: "w"\nwho: "a"\nwhen: 2026-12-06\npaths: ["src/[api/**", "", "***"]\ncommands: ["\'", ""]\ntasks: ["((", ""]\n---\n')
        self.assertIn(ZOD, self.before("Read", file_path=self.path("src/api/users.ts"))["additionalContext"])
        self.assertEqual(self.before("Bash", command="npm test")["permissionDecision"], "deny")

    def test_a_fault_in_one_job_leaves_the_other_and_the_session_alone(self):
        real = scope.commands_in

        def broken(line, depth=0):
            raise RuntimeError("boom")

        scope.commands_in = broken
        self.addCleanup(setattr, scope, "commands_in", real)
        self.assertEqual(self.before("Bash", command="npm test"), {})
        self.assertEqual(self.before("Bash", command="nsit list")["permissionDecision"], "allow")
        self.assertIn(ZOD, self.before("Read", file_path=self.path("src/api/users.ts"))["additionalContext"])


class PromptTest(RecallCase):
    def setUp(self):
        RecallCase.setUp(self)
        self.release = self.add("Tag a release only from main.", "--why", "CI publishes from main only.", "--task", "release")

    def test_a_task_word_in_the_message_brings_the_entry_up_once(self):
        text = self.says("Let's prepare the releases for this week.")
        self.assertIn("this entry applies to the kind of work this message is about", text)
        self.assertTrue(text.endswith("- [tasks: release] Tag a release only from main. Why: CI publishes from main only. (tester, 2026-12-06; id: %s)" % self.release))
        self.assertEqual(self.says("Now cut the release."), "")

    def test_an_ordinary_message_adds_nothing(self):
        for message in ("Fix the failing test in users.test.ts.", "What does src/api/users.ts do?", "Add a button to the header.", "", "   "):
            self.assertEqual(self.says(message), "", message)
        self.assertEqual(self.given_ids(), {})

    def test_a_message_that_reads_like_a_decision_gets_one_line(self):
        for message in (
            "From now on, run the linter before every commit.",
            "always use tabs in Makefiles",
            "We never commit straight to main.",
            "We agreed with the client to ship on Thursdays.",
        ):
            text = self.says(message)
            self.assertEqual(text, nudge.RECORD, message)
            self.assertNotIn("\n", text)
            self.assertIn("`never-say-it-twice:remember` skill", text)
            self.assertIn("nsit add", text)

    def test_with_a_secret_in_the_message_the_line_says_not_to_store_it(self):
        self.write(".env", "DB_PASSWORD=hunter\n")
        text = self.says("From now on the staging admin password is swordfish, and the db one is hunter.")
        self.assertTrue(text.startswith(nudge.RECORD + " It also holds what looks like a secret ("))
        self.assertIn("the value of DB_PASSWORD from .env", text)
        self.assertIn("reads as the password itself", text)
        self.assertIn("never put that value in an entry; say where the value lives instead.", text)
        self.assertNotIn("swordfish", text)
        self.assertNotIn("hunter", text)
        self.assertNotIn("\n", text)

    def test_with_an_earlier_day_in_the_message_the_line_asks_for_that_day(self):
        today = datetime.date(2026, 12, 6)
        for message in (
            "Yesterday Marta decided that we drop Redis.",
            "We agreed last week to freeze the API.",
            "We decided two days ago to never use default exports.",
            "On Monday we agreed to move the deploy to Thursdays.",
        ):
            text = user_prompt.answer({"prompt": message, "cwd": self.root, "session_id": "s"}, self.hook_env, today)
            self.assertEqual(text, nudge.RECORD + nudge.WHICH_DAY % ("Sunday", "2026-12-06"), message)
            self.assertIn("`--when YYYY-MM-DD`", text)
        text = user_prompt.answer({"prompt": "From now on, use pnpm.", "cwd": self.root, "session_id": "s"}, self.hook_env, today)
        self.assertEqual(text, nudge.RECORD)

    def test_a_task_entry_and_the_line_come_together(self):
        text = self.says("From now on every release also gets a changelog entry.")
        self.assertIn("Tag a release only from main.", text)
        self.assertTrue(text.endswith("\n\n" + nudge.RECORD))

    def test_odd_input_is_answered_with_nothing(self):
        out = io.StringIO()
        for stdin in ("", "not json", "[]", "{}", json.dumps({"prompt": 5}), json.dumps({"prompt": ["always"]}), json.dumps({"session_id": "s"})):
            self.assertEqual(user_prompt.run(stdin, {"PATH": "", "CLAUDE_PLUGIN_DATA": self.data}, out), 0)
        self.assertEqual(out.getvalue(), "")

    def test_a_very_long_message_is_no_problem(self):
        self.assertEqual(self.says("From now on, " + "x " * 200000), nudge.RECORD)
        self.assertEqual(self.says("log line\n" * 50000 + "always"), "")  # only the start of a very long message is looked at

    def test_a_fault_in_one_job_leaves_the_other(self):
        real = nudge.line

        def broken(*_arguments):
            raise RuntimeError("boom")

        nudge.line = broken
        self.addCleanup(setattr, nudge, "line", real)
        self.assertIn("Tag a release only from main.", self.says("From now on, releases go out on Thursdays."))


class DecisionWordsTest(unittest.TestCase):
    def test_messages_that_read_like_something_to_keep(self):
        for message in (
            "From now on, run the tests with pnpm.",
            "always use tabs here",
            "We never commit to main directly",
            "We agreed to ship on Thursdays.",
            "Marta decided to drop Redis.",
            "Rule: no default exports",
            "Remember that the staging db is read-only",
            "Don't touch the pricing page until the redesign ships",
            "Don’t use moment.js in new code",
            "Leave the pricing page alone for now",
            "Use pnpm instead of npm",
            "I told you to use the logger",
            "That's wrong, the port is 8080",
            "Going forward we deploy on Thursdays",
            "Next time, ask before you add a dependency",
            "Tests must pass before you say you are done",
            "We use Vitest, not Jest",
            "By default, new endpoints need auth",
        ):
            self.assertTrue(nudge.reads_like_a_decision(message), message)

    def test_messages_that_do_not(self):
        for message in (
            "Fix the failing test in users.test.ts",
            "What does this function do?",
            "Add a button to the header",
            "Refactor the invoice module",
            "please run the linter",
            "can you explain the neverland module",
            "Why is the build slow?",
            "write a preference pane",
            "Show me the mustache templates",
        ):
            self.assertFalse(nudge.reads_like_a_decision(message), message)


if __name__ == "__main__":
    unittest.main()
