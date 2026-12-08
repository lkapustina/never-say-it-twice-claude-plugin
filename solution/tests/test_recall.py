"""A scoped entry comes up at the moment it applies: once per session, and again after a compaction."""
import datetime
import io
import json
import os
import shlex
import time
import tempfile
import unittest

from helpers import GitCase, HookCase, fake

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


class GivenLatelyTest(RecallCase):
    """A command is not held back for an entry this session's index listed a moment ago."""

    def index_file(self):
        return os.path.join(self.data, "sessions", self.session + ".index.ids")

    def test_an_entry_the_index_listed_comes_as_a_note_with_the_result(self):
        self.assertIn("Run the tests with pnpm test, never npm test.", self.starts())
        answer = self.before("Bash", command="npm test")
        self.assertEqual(sorted(answer), ["additionalContext"])  # no denied call
        self.assertIn("this entry applies to this command", answer["additionalContext"])
        self.assertIn("- [commands: npm test] Run the tests with pnpm test, never npm test.", answer["additionalContext"])
        self.assertEqual(self.before("Bash", command="npm test -- --watch"), {})  # once
        with open(self.index_file(), encoding="utf-8") as handle:
            self.assertEqual(sorted(handle.read().split()), sorted(name[:-3] for name in self.files()))

    def test_an_entry_written_after_the_index_is_held_back(self):
        self.starts()
        new = self.add("Run the linter with make lint.", "--command", "eslint")
        reason = self.before("Bash", command="eslint src")["permissionDecisionReason"]
        self.assertIn("Held back once", reason)
        self.assertIn(new, reason)

    def test_an_entry_the_index_left_out_for_room_is_held_back(self):
        self.starts()
        with open(self.index_file(), "w", encoding="utf-8") as handle:
            handle.write("some-other-entry\n")  # as when there were more entries than fit
        self.assertEqual(self.before("Bash", command="npm test")["permissionDecision"], "deny")

    def test_an_index_from_long_ago_no_longer_counts(self):
        self.starts()
        long_ago = os.path.getmtime(self.index_file()) - recall.INDEX_MINUTES * 60 - 5
        os.utime(self.index_file(), (long_ago, long_ago))
        self.assertEqual(self.before("Bash", command="npm test")["permissionDecision"], "deny")
        self.assertEqual(self.before("Bash", command="npm test"), {})  # and then, as always, once

    def test_a_new_index_after_a_compaction_counts_again(self):
        self.starts()
        long_ago = os.path.getmtime(self.index_file()) - recall.INDEX_MINUTES * 60 - 5
        os.utime(self.index_file(), (long_ago, long_ago))
        self.starts("compact")
        self.assertNotIn("permissionDecision", self.before("Bash", command="npm test"))

    def test_a_subagent_never_saw_the_index(self):
        self.starts()
        self.assertEqual(self.before("Bash", command="npm test", agent_id="agent-7")["permissionDecision"], "deny")

    def test_another_session_and_a_session_without_an_index(self):
        self.starts()
        self.session = "another-session"
        self.assertEqual(self.before("Bash", command="npm test")["permissionDecision"], "deny")

    def test_an_entry_that_names_what_breaks_it_is_held_back_as_before(self):
        self.assertEqual(self.nsit("add", "--id", "no-deploy", "--rule", "Deploy from CI, never by hand.", "--why", "CI signs the build.", "--command", "npm run deploy", "--breaks-command", "npm run deploy*")[0], 0)
        self.starts()
        self.assertIn("breaks a rule of this project", self.before("Bash", command="npm run deploy")["permissionDecisionReason"])

    def test_a_file_named_by_the_same_command_still_gets_its_note(self):
        self.starts()
        answer = self.before("Bash", command="npm test src/api/users.ts")
        self.assertNotIn("permissionDecision", answer)
        self.assertIn("these entries apply to this command", answer["additionalContext"])
        self.assertIn("pnpm test", answer["additionalContext"])
        self.assertIn("src/api/**", answer["additionalContext"])


class SavedHereTest(RecallCase):
    """A command is not held back for an entry this session saved itself a moment ago."""

    LESSON = ("add", "--id", "venv-pytest", "--source", "failure", "--command", "pytest", "--rule", "Run the tests with .venv/bin/pytest.", "--why", "pytest is not on the PATH here.")

    def saves(self, *argv, **fields):
        """Run `nsit` for real, then the PostToolUse hook for that call with what it printed, as Claude Code does."""
        code, out, err = self.nsit(*argv)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.worked("nsit " + " ".join(shlex.quote(word) for word in argv), out, **fields), {})
        return out

    def saved_file(self, entry_id):
        return os.path.join(self.data, "sessions", "%s.saved.%s.ids" % (self.session, entry_id))

    def long_ago(self, entry_id):
        then = os.path.getmtime(self.saved_file(entry_id)) - recall.INDEX_MINUTES * 60 - 5
        os.utime(self.saved_file(entry_id), (then, then))

    def test_saved_in_this_session_and_then_the_command_runs(self):
        self.starts()
        self.assertIn("saved venv-pytest (", self.saves(*self.LESSON))
        answer = self.before("Bash", command=".venv/bin/pytest -q")  # the right command, which the entry for `pytest` applies to as well
        self.assertEqual(sorted(answer), ["additionalContext"])  # a note with the result, and no denied call
        self.assertIn("this entry applies to this command", answer["additionalContext"])
        self.assertIn("- [commands: pytest] Run the tests with .venv/bin/pytest.", answer["additionalContext"])
        self.assertEqual(self.before("Bash", command=".venv/bin/pytest tests/unit"), {})  # once, as always
        self.assertEqual(self.before("Bash", command="pytest -q"), {})

    def test_it_needs_no_index_of_the_session(self):
        self.saves(*self.LESSON)  # a session whose start the hook never saw
        self.assertEqual(sorted(self.before("Bash", command="pytest -q")), ["additionalContext"])

    def test_the_same_entry_in_another_session_is_held_back_once_as_before(self):
        self.starts()
        self.saves(*self.LESSON)
        self.session = "another-session"
        answer = self.before("Bash", command="pytest -q")
        self.assertEqual(answer["permissionDecision"], "deny")
        self.assertIn("Held back once by the never-say-it-twice plugin", answer["permissionDecisionReason"])
        self.assertIn("venv-pytest", answer["permissionDecisionReason"])
        self.assertEqual(self.before("Bash", command="pytest -q"), {})

    def test_a_subagent_starts_without_it(self):
        self.starts()
        self.saves(*self.LESSON)
        self.assertEqual(self.before("Bash", command="pytest -q", agent_id="agent-7")["permissionDecision"], "deny")
        self.assertEqual(sorted(self.before("Bash", command="pytest -q")), ["additionalContext"])  # the session itself: a note

    def test_what_a_subagent_saved_is_not_in_front_of_the_main_conversation(self):
        self.starts()
        self.saves(*self.LESSON, agent_id="agent-7")
        self.assertFalse(os.path.exists(self.saved_file("venv-pytest")))
        self.assertEqual(self.before("Bash", command="pytest -q")["permissionDecision"], "deny")

    def test_after_the_time_limit_it_is_held_back_again(self):
        self.starts()
        self.saves(*self.LESSON)
        self.long_ago("venv-pytest")
        self.assertEqual(self.before("Bash", command="pytest -q")["permissionDecision"], "deny")
        self.assertEqual(self.before("Bash", command="pytest -q"), {})

    def test_each_save_keeps_its_own_time(self):
        self.saves(*self.LESSON)
        self.long_ago("venv-pytest")
        self.saves("add", "--id", "make-lint", "--rule", "Run the linter with make lint.", "--why", "The Makefile sets the config path.", "--command", "eslint")
        self.assertEqual(sorted(self.before("Bash", command="eslint src")), ["additionalContext"])
        self.assertEqual(self.before("Bash", command="pytest -q")["permissionDecision"], "deny")  # the later save did not renew the earlier one
        self.assertEqual(recall.in_front(json.loads(self.call("PreToolUse")), self.hook_env), {"make-lint"})

    def test_update_and_supersede_count_as_well(self):
        lint = self.add("Run the linter with make lint.", "--command", "eslint")  # written by someone else
        self.assertIn("updated %s (" % lint, self.saves("update", lint, "--why", "The Makefile sets the config path."))
        self.assertEqual(sorted(self.before("Bash", command="eslint src")), ["additionalContext"])
        out = self.saves("supersede", self.pnpm, "--rule", "Run the unit tests with pnpm run test:unit, never npm test.", "--why", "The script was renamed.")
        new = out.split()[1]
        self.assertTrue(os.path.exists(self.saved_file(new)))
        answer = self.before("Bash", command="npm test")
        self.assertEqual(sorted(answer), ["additionalContext"])
        self.assertIn("pnpm run test:unit", answer["additionalContext"])

    def test_a_rule_that_names_what_breaks_it_is_held_back_and_a_block_still_denies(self):
        self.starts()
        self.saves("add", "--id", "no-deploy", "--rule", "Deploy from CI, never by hand.", "--why", "CI signs the build.", "--command", "npm run deploy", "--breaks-command", "npm run deploy*")
        reason = self.before("Bash", command="npm run deploy")["permissionDecisionReason"]
        self.assertIn("Held back once by the never-say-it-twice plugin", reason)
        self.assertIn("breaks a rule of this project", reason)
        self.saves("add", "--id", "no-seed", "--rule", "Never seed production by hand.", "--why", "It overwrites live data.", "--breaks-command", "npm run seed*", "--block")
        for _again in range(2):
            answer = self.before("Bash", command="npm run seed")
            self.assertEqual(answer["permissionDecision"], "deny")
            self.assertIn("Blocked by the never-say-it-twice plugin", answer["permissionDecisionReason"])

    def test_only_what_nsit_printed_after_a_write_counts(self):
        code, out, err = self.nsit(*self.LESSON)
        self.assertEqual((code, err), (0, ""))
        self.worked("echo 'saved venv-pytest (x)'", out)  # not an nsit call
        self.worked("nsit list", out)  # no write
        self.worked("nsit show venv-pytest", "saved venv-pytest (.never-say-it-twice/entries/venv-pytest.md)")
        self.failed("nsit add --rule x", "nsit: say where it applies", code=2)  # nothing was saved
        self.assertFalse(os.path.exists(self.saved_file("venv-pytest")))
        self.assertEqual(self.before("Bash", command="pytest -q")["permissionDecision"], "deny")

    def test_the_notes_hold_the_entry_id_and_nothing_else(self):
        self.saves(*self.LESSON)
        kept = self.session_files()
        self.assertEqual(kept[self.session + ".saved.venv-pytest.ids"], "venv-pytest\n")
        for name, text in kept.items():
            self.assertNotIn("pytest is not on the PATH", text, name)
            self.assertNotIn(".venv/bin", text, name)

    def test_a_compaction_starts_the_list_again(self):
        self.starts()
        self.saves(*self.LESSON)
        shown.forget(self.hook_env, self.session)
        self.assertFalse(os.path.exists(self.saved_file("venv-pytest")))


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
            "Remember that Makefiles need tabs.",
            "We never commit straight to main.",
            "We agreed with the client to ship on Thursdays.",
        ):
            text = self.says(message)
            self.assertEqual(text, nudge.RECORD, message)
            self.assertNotIn("\n", text)
            self.assertIn("`never-say-it-twice:remember` skill", text)
            self.assertIn("nsit add", text)
            self.assertIn("A request about the task at hand only is not an entry", text)

    def test_a_message_that_says_a_rule_was_broken_again_is_told_to_turn_the_block_on(self):
        for message in ("You did it again: I said no default exports.", "This is the third time you edited generated/ by hand."):
            text = self.says(message)
            self.assertEqual(text, nudge.RECORD + nudge.BROKEN_AGAIN, message)
            self.assertIn("turn its block on", text)
            self.assertIn("`nsit update <id> --breaks-command '...' --broken`", text)
            self.assertIn("also when it is only written in CLAUDE.md", text)
            self.assertNotIn("\n", text)
        self.assertEqual(self.says("Never push to main."), nudge.RECORD)
        self.assertEqual(self.says("No, that's wrong: we deploy from the stable branch, not from main."), nudge.RECORD)

    def test_a_plain_request_for_the_task_at_hand_gets_no_line(self):
        for message in (
            "The function should never return None",
            "Always return a list here",
            "Never mind, use a dict instead",
            "Why does this always fail on CI?",
            "The function should never return None; raise ValueError.",
            "Use a dict rather than a list for the lookup in this function.",
            "By default the limit should be 50 in this endpoint.",
        ):
            self.assertEqual(self.says(message), "", message)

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
            self.assertEqual(text, nudge.RECORD + nudge.WHICH_DAY + nudge.TODAY % ("Sunday", "2026-12-06"), message)
            self.assertIn("`--when YYYY-MM-DD`", text)
        text = user_prompt.answer({"prompt": "From now on, use pnpm.", "cwd": self.root, "session_id": "s"}, self.hook_env, today)
        self.assertEqual(text, nudge.RECORD)

    def test_with_a_day_it_holds_until_the_line_asks_for_that_day(self):
        today = datetime.date(2026, 12, 7)
        for message in (
            "Don't touch the billing module until Friday.",
            "Leave the pricing page alone till the end of the month.",
            "From now on and for the next two weeks, no deploys.",
            "We agreed to freeze the API until 2026-12-20.",
        ):
            text = user_prompt.answer({"prompt": message, "cwd": self.root, "session_id": "s"}, self.hook_env, today)
            self.assertIn(nudge.UNTIL_DAY, text, message)
            self.assertTrue(text.endswith(" Today is Monday 2026-12-07."), message)
            self.assertNotIn("\n", text)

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
        self.assertEqual(self.says("log line\n" * 50000 + "from now on"), "")  # only the start of a very long message is looked at

    def test_a_fault_in_one_job_leaves_the_other(self):
        real = nudge.line

        def broken(*_arguments):
            raise RuntimeError("boom")

        nudge.line = broken
        self.addCleanup(setattr, nudge, "line", real)
        self.assertIn("Tag a release only from main.", self.says("From now on, releases go out on Thursdays."))


class DecisionWordsTest(unittest.TestCase):
    def test_messages_that_speak_about_the_project_or_about_later(self):
        for message in (
            "From now on, run the tests with pnpm.",
            "We agreed to ship on Thursdays.",
            "Marta decided to drop Redis.",
            "Yesterday Marta, our tech lead, decided that every file in src/api starts with an owner line.",
            "Remember that the staging db is read-only",
            "I told you to use the logger",
            "We no longer use moment.js.",
            "The old endpoint is no longer supported.",
            "We switched to pnpm last week.",
            "That's our convention: one component per file.",
            "Let's keep the old endpoint names.",
            "The team wants every PR to have a changelog line.",
            "We never commit to main directly",
            "We always squash before merging.",
            "We use Vitest, not Jest",
            "Rule: no default exports",
            "Going forward we deploy on Thursdays",
            "In future, ask before you add a dependency.",
            "Don't touch the pricing page until the redesign ships",
            "Leave the pricing page alone for now",
            "The payments folder is off-limits.",
            "You shouldn't have pushed without asking.",
            "Stop adding comments to every line.",
            "Don’t ever force-push to main.",
            "The client wants the report as a PDF.",
            "For the record, deploys happen on Tuesdays.",
        ):
            self.assertTrue(nudge.reads_like_a_decision(message), message)

    def test_a_correction_gets_the_line(self):
        for message in (
            "No, that's wrong: we deploy from the release branch, not from main.",
            "You did it again: I said no default exports.",
            "Wrong again, tests go next to the source file.",
            "This is the third time you edited generated/ by hand.",
            "That's not right: migrations live in db/migrations, not in src.",
            "Nope, we keep one class per file.",
            "That's wrong. In this repo components are generated by the CLI.",
            "Hold on, we format Python with ruff, not black.",
            "I said no new dependencies without asking first.",
            "That's the exact thing I banned last week: no singletons in the service layer.",
            "Correction: unit tests in this project are table-driven.",
        ):
            self.assertTrue(nudge.reads_like_a_decision(message), message)

    def test_a_bare_standing_order_gets_the_line(self):
        for message in (
            "Never push to main.",
            "Never commit .env files.",
            "Always run the linter before you commit.",
            "Please never force-push to a shared branch.",
            "Also, always use the project logger, never console.log.",
            "Never use var in this codebase.",
            "Don't add new global state, ever.",
            "Don't touch anything under infra/terraform without asking me first.",
            "Use UTC for every timestamp we store. No exceptions.",
            "Don't merge on red CI, no matter how small the change is.",
        ):
            self.assertTrue(nudge.reads_like_a_decision(message), message)

    def test_again_with_a_file_name_in_it_reads_as_broken_again(self):
        for message in (
            "You edited generated/config.py by hand again, that is the third time.",
            "You changed db/migrations/002_add_users.sql again.",
            "You committed the .env file again!",
            "You modified package-lock.json again even though I told you not to.",
            "You pushed to main again.",
            "Make sure this cannot happen again",
            "Don't let this happen again.",
            "I fixed it by hand. That must not happen again.",
        ):
            self.assertTrue(nudge.says_again(message), message)
            self.assertTrue(nudge.reads_like_a_decision(message), message)
        for message in (
            "Run the tests again.",
            "Try again with the other parser.",
            "The test failed again, look at the log.",
            "Can you run generated/config.py again?",
            "You ran npm install. Run it again with --force.",
            "This is the second time the build is red today, what changed?",
        ):
            self.assertFalse(nudge.says_again(message), message)
            self.assertFalse(nudge.reads_like_a_decision(message), message)

    def test_what_a_named_person_wants_gets_the_line(self):
        for message in (
            "Marta wants handlers to return plain dicts, not Response objects, since the gateway team parses them. Add a /health handler to src/api/handlers.py.",
            "Oleg asked us to keep the v1 endpoints.",
            "Anna prefers one commit per PR.",
            "Add the handler, and since Jean-Luc insists on type hints, annotate it.",
            "Marta Kowalska said no force pushes on shared branches.",
            "Priya expects every endpoint to have an OpenAPI entry.",
            "Tomas from the platform team wants logs as JSON.",
            "Marta and Oleg want the migrations squashed before a release.",
            "Sven would prefer tabs in the Makefiles.",
            "Dmitri doesn't want lodash in new code.",
            "Chen said to use the staging bucket for uploads.",
            "Fix the header. Also Ines says we always sort imports.",
            "Seo-yeon said that all user-facing strings must go through the i18n function.",
            "Could you bump the lint config? D'Arcy prefers 100 columns.",
            "Add a retry, and note that Santiago asked for exponential backoff, not fixed delays.",
            "Quick one: add a docstring. Per Aurelio, docstrings are Google style.",
            "Implement the limiter. Ximena's requirement is a limit per API key.",
            "Pavel said security patches go to the release branch first.",
            "lucia wants the config in YAML, not JSON. Convert settings.json.",
            "marta asked us to keep handlers thin",
        ):
            self.assertTrue(nudge.reads_like_a_decision(message), message)
            self.assertTrue(nudge.names_a_wish(message), message)

    def test_the_line_for_a_named_person_says_to_record_who(self):
        with tempfile.TemporaryDirectory() as root:
            said = nudge.line("Marta wants handlers to return plain dicts, not Response objects. Add a /health handler.", root, {})
            self.assertEqual(said, nudge.RECORD + nudge.NAMED)
            self.assertIn("It passes on what a named person wants", said)
            self.assertIn("with that person as `--who`", said)
            self.assertEqual(nudge.line("From now on, use pnpm.", root, {}), nudge.RECORD)

    def test_a_tool_a_pronoun_or_a_question_about_a_person_does_not(self):
        for message in (
            "Python wants an indented block here.",
            "It wants a string, not bytes.",
            "Jest says 3 tests failed.",
            "The API expects a JSON body.",
            "Linter wants a trailing comma.",
            "linter wants a trailing comma",
            "TypeScript wants an explicit type here.",
            "Docker says the port is taken.",
            "This expects a list.",
            "She said it works now.",
            "eslint wants me to add a semicolon",
            "the linter wants us to rename it",
            "Git says the branch has diverged.",
            "Nobody wants that popup, remove it.",
            "Users expect the button to be on the right.",
            "Tomas says the login page is down, can you check the logs?",  # news about the task, not a rule
            "Ask Marta whether the fix is live.",
            "Anna's branch is behind main, rebase mine on it.",
            "Does Oleg want this as one PR or two?",
            "If Priya wants the old layout back, how much work is that?",
            "Is it true that Wojciech insists on Python 3.12? Which of our files would break?",
            "Per Jira, the ticket is closed.",
        ):
            self.assertFalse(nudge.reads_like_a_decision(message), message)

    def test_an_order_about_the_task_at_hand_does_not(self):
        for message in (
            "The function should never return None",
            "Always return a list here",
            "Never mind, use a dict instead",
            "Never seen this error before, can you look?",
            "Always fails on the second request, why?",
            "Always use a dict for the lookup in this function.",
            "Never commit this file.",
            "No, the total is wrong, it should be 42.",
            "That's wrong, we need the sum, not the mean.",
            "No, use the other endpoint for this.",
            "We have a bug in the parser, the tokens are wrong.",
            "We keep getting a timeout in the integration test.",
            "Wrong file, I meant utils.py.",
            "Incorrect output: expected 3 rows, got 2.",
        ):
            self.assertFalse(nudge.reads_like_a_decision(message), message)

    def test_a_message_that_says_it_happened_again(self):
        for message in (
            "You did it again: I said no default exports.",
            "Wrong again, tests go next to the source file.",
            "This is the third time you edited generated/ by hand.",
            "I told you twice already that fixtures are generated.",
            "You keep adding semicolons, we don't use them.",
            "Not again. Stop reformatting files you don't touch.",
            "For the last time: no any in TypeScript.",
            "You broke the rule about snapshots again.",
            "Ugh, you ran the formatter on the whole repo again.",
            "How many times do I have to say that the API layer must not import from the UI?",
            "I keep telling you: no console.log in committed code. Third time now.",
        ):
            self.assertTrue(nudge.says_again(message), message)
            self.assertTrue(nudge.reads_like_a_decision(message), message)

    def test_a_message_that_does_not_say_so(self):
        for message in (
            "Never push to main.",
            "No, that's wrong: we deploy from the release branch, not from main.",
            "From now on, use pnpm.",
            "Run it again with the verbose flag.",
            "Can you run the tests again?",
            "The third time the loop runs it crashes.",
            "It broke again after the last change, check the diff.",
            "We got a 500 on login again.",
            "Why did the test fail twice?",
            "Try again, the server is up now.",
            "This is the second time the build is red today, what changed?",
            "Again, please, but slower.",
        ):
            self.assertFalse(nudge.says_again(message), message)

    def test_words_that_are_common_in_a_plain_request_do_not_count_alone(self):
        for message in (
            "Why does this always fail on CI?",
            "The function should never return None; raise ValueError.",
            "Use a dict rather than a list for the lookup in this function.",
            "By default the limit should be 50 in this endpoint.",
            "The parser must reject empty input.",
            "Use a set instead of a list here.",
            "I prefer a dict for this lookup.",
            "Next time the user logs in, show the banner.",
            "Every time the button is clicked the counter should go up.",
            "Add a retry: each time the request fails, wait twice as long.",
            "always use tabs here",
            "Make sure the list is sorted before you return it.",
            "Don't change the public API in this fix.",
            "Refactor the parser but leave the lexer alone.",
            "Loop until the queue is empty.",
            "That's wrong, the total should be 42.",
            "Remember to update the test after you change the function.",
        ):
            self.assertFalse(nudge.reads_like_a_decision(message), message)

    def test_a_question_or_a_what_if_about_the_task_is_not_a_habit_of_the_team(self):
        for message in (
            "Can we use a generator here?",
            "Should we always validate the input in this handler?",
            "Why don't we use a dict here?",
            "If we switched to tabs, how many files would change?",
            "When did we decide on the cache size? I can't find it.",
            "Is the redesign merged?",
        ):
            self.assertFalse(nudge.reads_like_a_decision(message), message)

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


class EndsOnAMessageTest(HookCase):
    def message(self, prompt, today):
        return user_prompt.answer({"prompt": prompt, "cwd": self.root, "session_id": self.session}, self.hook_env, today) or ""

    def test_a_day_that_passes_during_a_long_session(self):
        self.add("No deploys.", "--why", "The audit is running.", "--command", "npm run deploy", "--until", "2026-12-06")
        self.assertEqual(self.message("Fix the header.", datetime.date(2026, 12, 6)), "")
        text = self.message("Fix the footer.", datetime.date(2026, 12, 7))
        self.assertEqual(
            text,
            "Project memory (never-say-it-twice): the plugin ended what is listed here just now, because its \"Until\" was reached. "
            "It no longer applies: do not follow it from here on. Tell the person in one line.\n"
            '- "No deploys." Ended because its end date, 2026-12-06, has passed. (id: no-deploys)',
        )
        self.assertEqual(self.store.get("no-deploys").status, "expired")
        self.assertEqual(self.message("And the sidebar.", datetime.date(2026, 12, 7)), "")  # said once
        self.assertEqual(self.before("Bash", command="npm run deploy"), {})  # and no longer held back

    def test_a_condition_that_is_met_between_two_messages(self):
        self.add("Keep the v1 routes.", "--path", "src/routes/**", "--until-path", "docs/v2-migration.md")
        self.assertEqual(self.says("Fix the header."), "")
        self.write("docs/v2-migration.md", "# done\n")
        text = self.says("Fix the footer.")
        self.assertIn('- "Keep the v1 routes." Ended because docs/v2-migration.md exists. (id: keep-v1-routes)', text)
        self.assertEqual(self.store.get("keep-v1-routes").ended_why, "Ended by the plugin: docs/v2-migration.md exists.")

    def test_an_ended_entry_is_not_brought_up_by_its_task_word_in_the_same_message(self):
        self.add("Tag a release only from main.", "--task", "release", "--until", "2026-12-06")
        text = self.message("Prepare the release.", datetime.date(2026, 12, 7))
        self.assertIn("the plugin ended what is listed here just now", text)
        self.assertNotIn("applies to the kind of work this message is about", text)

    def test_a_fault_while_ending_leaves_the_other_jobs(self):
        from nsit import until

        self.add("Tag a release only from main.", "--task", "release")
        real = until.end_reached

        def broken(*_arguments):
            raise RuntimeError("boom")

        until.end_reached = broken
        self.addCleanup(setattr, until, "end_reached", real)
        self.assertIn("Tag a release only from main.", self.says("From now on every release gets a changelog entry."))


class SaidToHaveHappenedTest(HookCase):
    def setUp(self):
        HookCase.setUp(self)
        self.pricing = self.add(
            "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--who", "Anna", "--path", "src/pricing/**", "--until", "the redesign branch is merged"
        )

    def test_a_message_that_says_so_gets_a_note_that_names_the_entry(self):
        text = self.says("The redesign is merged, so update the pricing page.")
        self.assertEqual(
            text,
            "Project memory (never-say-it-twice): this message reads as if the end of an entry has come. Check that it has really "
            "happened, and ask the person if you cannot tell. If it has, end the entry with `nsit retire <id> --why '...'` and tell "
            "the person in one line. If it has not, leave the entry as it is.\n"
            "- [paths: src/pricing/**] Leave the pricing page alone. Why: The redesign will replace it. Until: the redesign branch is merged. "
            "(Anna, 2026-12-06; id: leave-pricing-page-alone)",
        )
        self.assertEqual(self.store.get(self.pricing).status, "active")  # the plugin does not end it: only a person can tell

    def test_the_note_comes_once_per_session_and_again_after_a_compaction(self):
        self.assertIn("leave-pricing-page-alone", self.says("The redesign is merged."))
        self.assertEqual(self.says("The redesign got merged yesterday, go ahead."), "")
        self.starts("compact")
        self.assertIn("leave-pricing-page-alone", self.says("The redesign is merged."))

    def test_a_question_a_plan_or_another_subject_gets_none(self):
        for message in ("Is the redesign merged?", "Once the redesign is merged, update the pricing page.", "The redesign is not merged yet.", "Merge the redesign.", "The hotfix is merged."):
            self.assertEqual(self.says(message), "", message)
        self.assertEqual(self.given_ids(), {})

    def test_without_a_place_to_note_it_nothing_is_added(self):
        self.hook_env["CLAUDE_PLUGIN_DATA"] = os.path.join(self.root, ".never-say-it-twice", "data")
        self.hook_env["TMPDIR"] = os.path.join(self.root, "no", "such", "folder", "\0")
        self.assertEqual(self.says("The redesign is merged."), "")

    def test_an_entry_that_holds_a_secret_is_not_repeated(self):
        token = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")
        self.write(
            ".never-say-it-twice/entries/by-hand.md",
            '---\nstatus: active\nrule: "Deploy with %s"\nwhy: "w"\nwho: "a"\nwhen: 2026-12-06\nuntil: "the audit is done"\n---\n' % token,
        )
        self.assertEqual(self.says("The audit is done."), "")


class GitEndsOnAMessageTest(GitCase):
    def test_a_branch_merged_during_the_session(self):
        self.branch_with_work("redesign")
        self.assertEqual(self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--path", "src/web/**", "--until-branch", "redesign")[0], 0)
        self.assertEqual(self.says("Fix the header."), "")
        self.git("merge", "-q", "--no-ff", "redesign", "-m", "merge redesign")
        text = self.says("Fix the footer.")
        self.assertIn('- "Leave the pricing page alone." Ended because the branch redesign is merged into main. (id: leave-pricing-page-alone)', text)
        self.assertEqual(self.before("Edit", file_path=self.path("src/web/format.js")), {})


if __name__ == "__main__":
    unittest.main()
