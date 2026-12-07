"""What a failed command may teach: when Claude is asked, and what is kept about the failure."""
import io
import json
import unittest

from helpers import HookCase, fake

from nsit import failures, post_tool_use, stop

PNPM = "Error: this workspace is managed with pnpm. Use pnpm test."


class KindTest(unittest.TestCase):
    CASES = (
        # the command itself does not fit the project: a lesson
        ("npm test", 1, 'npm ERR! Missing script: "test"', "lesson"),
        ("npm test", 1, "> test\n> vitest\n\nsh: 1: vitest: not found", "lesson"),
        ("npm test", 1, "Error: this workspace is managed with pnpm", "lesson"),
        ("yarn install", 1, 'error This project\'s package.json defines "packageManager": "pnpm@9".', "lesson"),
        ("python manage.py migrate", 1, "ModuleNotFoundError: No module named 'django'", "lesson"),
        ("make lint", 2, "make: *** No rule to make target 'lint'.  Stop.", "lesson"),
        ("nosuch --version", 127, "bash: line 1: nosuch: command not found", "lesson"),
        ("./scripts/release.sh", 126, "", "lesson"),
        ("docker compose up -d", 1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock.", "lesson"),
        ("./scripts/deploy.sh staging", 1, "DEPLOY_ENV must be set", "lesson"),
        ("pytest --fast", 4, "ERROR: usage: pytest [options]\npytest: error: unrecognized arguments: --fast", "lesson"),
        # the code's own report: no lesson as it stands
        ("npm test", 1, " Tests: 2 failed, 10 passed", "code"),
        ("pytest -q", 1, "FAILED tests/test_a.py::test_x - AssertionError: assert 1 == 2\n1 failed, 3 passed", "code"),
        ("python app.py", 1, 'Traceback (most recent call last):\n  File "app.py", line 3\nValueError: bad', "code"),
        ("cd web && tsc --noEmit", 2, "src/a.ts(3,5): error TS2322: Type 'string' is not assignable", "code"),
        ("cargo build", 101, "error[E0308]: mismatched types", "code"),
        ("go test ./...", 1, "--- FAIL: TestX (0.00s)\nFAIL", "code"),
        ("gcc main.c", 1, "main.c:3:5: error: expected ';'", "code"),
        # the exit code is an answer
        ("grep -r foo src", 1, "", "answer"),
        ("ls /nope", 2, "ls: cannot access '/nope': No such file or directory", "answer"),
        ("git diff --exit-code", 1, "", "answer"),
        ("test -f package.json && cat package.json", 1, "", "answer"),
        ("nsit add --rule x --why y --everywhere", 3, "nsit: not saved: the memory already has this rule.", "answer"),
        # cannot be told from the output
        ("npm test", 1, "npm ERR! Test failed.  See above for more details.", "unclear"),
        ("make build", 2, "make: *** [Makefile:3: build] Error 1", "unclear"),
        ("git push origin main", 1, " ! [remote rejected] main -> main (protected branch hook declined)", "unclear"),
        ("./run-all.sh", 1, "", "unclear"),
    )

    def test_failures_are_told_apart_by_what_the_hook_is_given(self):
        for command, code, output, expected in self.CASES:
            self.assertEqual(failures.kind("Exit code %d\n%s" % (code, output), command), expected, "%s: %s" % (command, output))

    def test_a_program_with_its_first_plain_words(self):
        names = lambda command: [program.name for program in failures.programs(command)]  # noqa: E731
        self.assertEqual(names("cd web && FOO=1 npm run build -- --watch"), ["npm"])
        self.assertEqual(names("npm test; pnpm test"), ["npm", "pnpm"])
        self.assertEqual(names("grep x y | sort"), [])
        one, other = failures.programs("npm run build")[0], failures.programs("npm run test")[0]
        self.assertNotEqual(one.hash, other.hash)
        self.assertEqual(failures.programs("npm test")[0].hash, failures.programs("cd web && npm test -- --watch=false")[0].hash)

    def test_only_a_plain_program_name_is_kept_as_a_name(self):
        token = fake("ghp_", "AbCdEf0123456789", "AbCdEf0123456789")
        for command in (token + " --version", "./deploy-" + token + ".sh", "/opt/Tools/Run.Me now", "python3.12 -m pytest"):
            (program,) = failures.programs(command)
            self.assertEqual(program.name, "", command)
            self.assertRegex(program.token(), r"^fail:[0-9a-f]{16}$")
        self.assertEqual(failures.programs("npm test")[0].token()[-4:], ":npm")

    def test_which_failures_of_a_turn_are_still_open(self):
        notes = ["fail:aaaa:npm", "fail:bbbb", "edit", "ok:aaaa", "fail:cccc:make", "fail:cccc:make"]
        self.assertEqual(failures.open_failures(notes), [("bbbb", ""), ("cccc", "make")])  # aaaa: a file was edited, then it worked
        self.assertEqual(failures.still_failing(notes), ["bbbb", "cccc"])
        self.assertEqual(failures.open_failures(notes + ["rec"]), [])
        self.assertEqual(failures.open_failures(notes + ["rec", "fail:dddd:tox"]), [("dddd", "tox")])
        self.assertEqual(failures.open_failures(["ok:aaaa", "asked", "edit", "grant:some-entry"]), [])
        # It worked again and no file was edited in between: something else made it work. Still open, no longer failing.
        self.assertEqual(failures.open_failures(["fail:aaaa:make", "ok:bbbb", "ok:aaaa"]), [("aaaa", "make")])
        self.assertEqual(failures.still_failing(["fail:aaaa:make", "ok:bbbb", "ok:aaaa"]), [])
        self.assertEqual(failures.open_failures(["fail:aaaa:make", "ok:aaaa", "edit"]), [("aaaa", "make")])  # an edit after it worked changes nothing
        self.assertEqual(failures.open_failures(["fail:aaaa:make", "edit", "fail:aaaa:make", "edit", "ok:aaaa"]), [])
        # A failure that read like the code's own report counts only once it worked again with no file edited.
        self.assertEqual(failures.open_failures(["soft:aaaa:make"]), [])
        self.assertEqual(failures.still_failing(["soft:aaaa:make"]), ["aaaa"])
        self.assertEqual(failures.open_failures(["soft:aaaa:make", "edit", "ok:aaaa"]), [])
        self.assertEqual(failures.open_failures(["soft:aaaa:make", "ok:aaaa"]), [("aaaa", "make")])
        # A failure that read like a lesson, and whether another command worked after it.
        self.assertEqual(failures.open_failures(["lesson:aaaa:npm"]), [("aaaa", "npm")])
        self.assertEqual(failures.found_the_way(["lesson:aaaa:npm"]), [])
        self.assertTrue(failures.waits_for_a_command(["lesson:aaaa:npm"]))
        self.assertEqual(failures.found_the_way(["lesson:aaaa:npm", "ran"]), [("aaaa", "npm")])
        self.assertFalse(failures.waits_for_a_command(["lesson:aaaa:npm", "ran"]))
        self.assertEqual(failures.found_the_way(["lesson:aaaa:python", "fail:bbbb:make", "ok:bbbb"]), [("aaaa", "python")])
        self.assertEqual(failures.found_the_way(["ran", "lesson:aaaa:npm"]), [])  # what worked before the failure says nothing
        self.assertEqual(failures.found_the_way(["lesson:aaaa:npm", "fail:aaaa:npm", "ran"]), [("aaaa", "npm")])  # once a lesson, it stays one
        self.assertEqual(failures.found_the_way(["fail:aaaa:make", "ran", "ok:aaaa"]), [])
        self.assertEqual(failures.question(["lesson:aaaa:npm", "ran", "rec"]), "")
        self.assertEqual(failures.question(["lesson:aaaa:npm", "edit", "ok:aaaa"]), "")  # the code was fixed
        self.assertEqual(failures.question(["lesson:aaaa:npm", "ran"]), failures.ASK_FIRMLY % ("`npm`", ""))
        self.assertEqual(failures.question(["lesson:aaaa:npm", "fail:bbbb:make", "ran"]), failures.ASK_FIRMLY % ("`npm`", " (`make` failed as well)"))
        self.assertEqual(failures.question(["fail:bbbb:make", "ok:bbbb"]), failures.ASK_AT_THE_END % "`make`")
        self.assertEqual(failures.question(["soft:bbbb:make"]), "")
        self.assertEqual(failures.names_text([("a", "npm")]), "`npm`")
        self.assertEqual(failures.names_text([("a", "npm"), ("b", "make")]), "`npm` and `make`")
        self.assertEqual(failures.names_text([("a", "npm"), ("b", "")]), "`npm` and 1 other command")
        self.assertEqual(failures.names_text([("a", ""), ("b", "")]), "2 commands")


class AskTest(HookCase):
    def test_a_failure_that_reads_like_a_lesson_gets_a_note_once_per_program(self):
        note = self.failed("npm test", PNPM)
        self.assertEqual(note, failures.ASK)
        self.assertIn("nsit add --source failure --command", note)
        self.assertIn('Right: "Run make setup before make test." Wrong: "If make test fails, run make setup."', note)
        self.assertIn("When more than one thing failed on the way, the rule is the whole working way from the start.", note)
        self.assertIn("If the code was at fault, or it was a one-off, record nothing.", note)
        self.assertEqual(self.failed("npm test -- --watch=false", PNPM), "")  # the same program: asked already
        self.assertEqual(self.failed("yarn install", "error Use pnpm install"), failures.ASK)  # another one
        self.session = "another-session"
        self.assertEqual(self.failed("npm test", PNPM), failures.ASK)

    def test_the_codes_own_report_and_an_answer_get_nothing_now_or_later(self):
        self.says("Fix the failing test.")
        self.assertEqual(self.failed("npm test", "Tests: 2 failed, 10 passed"), "")
        self.assertEqual(self.failed("grep -r TODO src"), "")
        self.assertEqual(self.failed("pytest -q", "1 failed, 3 passed"), "")
        self.assertEqual(self.stops(), "")  # the tests still fail: that is the code's business, not a lesson
        self.assertNotIn("fail:", "".join(self.session_files().values()))
        self.after("Edit", file_path=self.path("src/app.py"), old_string="a", new_string="b")
        self.worked("npm test")  # fixed
        self.assertEqual(self.stops(), "")

    def test_an_unclear_failure_is_asked_about_once_when_the_turn_ends(self):
        self.says("Build it.")
        self.assertEqual(self.failed("make build", "make: *** [Makefile:3: build] Error 1", code=2), "")
        asked = self.stops()
        self.assertEqual(asked, failures.ASK_AT_THE_END % "`make`")
        self.assertIn("Asked once by the never-say-it-twice plugin", asked)
        self.assertIn("If there is nothing to record", asked)
        self.assertIn("that is a fine answer: record nothing", asked)
        self.assertIn("giving the person your answer once more", asked)  # with `claude -p`, the last message is the result
        # Once only, whatever Claude answers and however often the turn tries to end.
        self.assertEqual(self.stops(active=True), "")
        self.assertEqual(self.stops(), "")
        self.assertEqual(self.failed("make build", "make: *** [Makefile:3: build] Error 1", code=2), "")
        self.assertEqual(self.stops(), "")

    def test_claude_code_saying_the_turn_already_goes_on_is_enough_to_stay_quiet(self):
        self.says("Build it.")
        self.failed("make build", "Error 1", code=2)
        self.assertEqual(self.stops(active=True), "")

    def test_a_lesson_that_was_asked_about_and_not_recorded_is_asked_about_at_the_end(self):
        self.says("Run the tests.")
        self.assertEqual(self.failed("npm test", PNPM), failures.ASK)
        self.worked("pnpm test")  # another program working does not settle it: it shows that the working way was found
        self.assertEqual(self.stops(), failures.ASK_FIRMLY % ("`npm`", ""))

    def test_a_lesson_with_the_working_way_found_is_asked_about_firmly(self):
        # `python -m pytest` is not installed, `make test` misses its database, `make setup && make test` works.
        self.says("Run the tests.")
        self.assertEqual(self.failed("python -m pytest", "/usr/bin/python: No module named pytest"), failures.ASK)
        self.assertEqual(self.failed("make test", "RuntimeError: the test database is missing", code=2), "")
        self.worked("make setup && make test")
        asked = self.stops()
        self.assertEqual(asked, failures.ASK_FIRMLY % ("`python`", " (`make` failed as well)"))
        self.assertIn("`python` failed in this turn in a way that looked like the wrong tool or a missing step for this project", asked)
        self.assertIn("another command worked afterwards, and nothing was recorded in the project memory since", asked)
        self.assertIn("record it now, unless an entry in the memory already says it", asked)
        self.assertIn('Right: "Run make setup before make test." Wrong: "If make test fails, run make setup."', asked)
        self.assertIn("Record nothing only if the memory already has it", asked)  # Claude is still free to record nothing
        self.assertIn("You will not be asked again.", asked)
        self.assertEqual(self.stops(active=True), "")  # once only
        self.assertEqual(self.stops(), "")

    def test_the_firm_question_is_only_for_a_lesson_after_which_something_worked(self):
        self.says("Run the tests.")
        self.failed("npm test", PNPM)
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`npm`")  # nothing worked: the soft question
        self.says("Try again.")
        self.failed("npm test", PNPM)
        self.worked("ls -la")  # a listing is no working way
        self.worked("nsit list")
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`npm`")
        self.says("Build it.")
        self.failed("make build", "make: *** [Makefile:3: build] Error 1", code=2)  # unclear, not a lesson
        self.worked("pnpm build")
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")
        self.says("And the tests once more.")
        self.failed("npm test", PNPM)
        self.worked("pnpm test")
        self.worked("nsit add --source failure --command 'npm test' --rule 'Run the tests with pnpm test.' --why 'The workspace uses pnpm.'")
        self.assertEqual(self.stops(), "")  # recorded: nothing is asked

    def test_a_fixed_bug_settles_it(self):
        self.says("Fix the build.")
        self.failed("make build", "Error 1", code=2)
        self.failed("./run-all.sh", "")
        self.after("Edit", file_path=self.path("src/app.c"), old_string="a", new_string="b")  # the code was changed ...
        self.worked("cd . && make build")  # ... and now it builds
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "1 command")  # the script never worked again
        self.says("And again.")
        self.failed("make build", "Error 1", code=2)
        self.after("Write", file_path=self.path("src/new.c"), content="x")
        self.failed("make build", "Error 1", code=2)
        self.after("Edit", file_path=self.path("src/new.c"), old_string="a", new_string="b")
        self.worked("make build")
        self.assertEqual(self.stops(), "")

    def test_a_program_that_worked_again_without_a_change_to_the_code_is_asked_about(self):
        # `make test` fails, `make setup` is run, `make test` passes: no file was edited, so it was not the code.
        self.says("Run the tests.")
        self.assertEqual(self.failed("make test", "RuntimeError: the test database is missing", code=2), "")
        self.worked("make setup")
        self.worked("make test")
        asked = self.stops()
        self.assertEqual(asked, failures.ASK_AT_THE_END % "`make`")
        self.assertIn("A command that worked later counts too when no file was edited in between", asked)
        self.assertIn("--rule '<what to do from the start>'", asked)
        self.assertIn('Right: "Run make setup before make test." Wrong: "If make test fails, run make setup."', asked)
        self.assertIn("When more than one thing failed on the way, the rule is the whole working way from the start.", asked)
        self.assertEqual(self.stops(), "")  # once
        # The same turn with the lesson recorded: nothing is asked.
        self.says("Run the tests again.")
        self.failed("make test", "RuntimeError: the test database is missing", code=2)
        self.worked("make setup")
        self.worked("make test")
        self.worked("nsit add --source failure --command 'make test' --rule 'Run make setup once before make test.' --why 'The test database is made by it.'")
        self.assertEqual(self.stops(), "")

    def test_reading_a_file_or_a_subagents_edit_is_no_change_to_the_code(self):
        self.says("Run the tests.")
        self.failed("make test", "boom", code=2)
        self.after("Read", file_path=self.path("Makefile"))
        self.after("Edit", file_path=self.path("src/app.c"), old_string="a", new_string="b", agent_id="agent-7")
        self.worked("make test")
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")

    def test_recording_something_settles_what_failed_before_it(self):
        self.says("Run the tests.")
        self.failed("npm test", PNPM)
        self.worked("pnpm test")
        self.worked("nsit add --source failure --command 'npm test' --rule 'Run pnpm test, never npm test.' --why 'The workspace is pnpm.'")
        self.assertEqual(self.stops(), "")
        self.failed("make build", "Error 1", code=2)  # after the entry: open again
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")

    def test_looking_at_the_memory_records_nothing(self):
        self.says("Run the tests.")
        self.failed("make build", "Error 1", code=2)
        self.worked("nsit list")
        self.worked("echo nsit add")
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")

    def test_a_new_message_starts_again(self):
        self.says("Build it.")
        self.failed("make build", "Error 1", code=2)
        self.says("Never mind. What does the Makefile do?")
        self.assertEqual(self.stops(), "")

    def test_a_turn_that_no_message_started_is_still_its_own_turn(self):
        self.failed("make build", "Error 1", code=2)
        self.turn_number += 1  # the hook for the message did not run: only the id tells the turns apart
        self.assertEqual(self.stops(), "")
        self.failed("make test", "Error 1", code=2)
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")

    def test_the_example_of_the_brief(self):
        # Session one: npm test fails, pnpm test works, nobody typed a rule.
        self.says("Run the tests.")
        self.assertEqual(self.failed("npm test", PNPM), failures.ASK)
        self.worked("pnpm test")
        rule = "Run the tests with pnpm test, never npm test."
        code, _out, err = self.nsit("add", "--source", "failure", "--command", "npm test", "--rule", rule, "--why", "The workspace is managed with pnpm; npm cannot resolve it.")
        self.assertEqual(code, 0, err)
        self.worked("nsit add --source failure --command 'npm test' --rule '...' --why '...'")
        self.assertEqual(self.stops(), "")
        self.assertIn('source: "failure"\n', self.read("run-tests-pnpm-test-never-npm"))
        text = self.read("run-tests-pnpm-test-never-npm")
        self.assertIn('who: "nobody: learned from a failed command"\n', text)  # nobody decided it
        # Session two starts with the lesson in front of Claude. Should it run npm test all the same, the lesson comes with the result.
        self.session = "the-next-session"
        self.assertIn("- [commands: npm test] " + rule, self.starts())
        self.assertEqual(self.before("Bash", command="pnpm test"), {})
        again = self.before("Bash", command="npm test")
        self.assertNotIn("permissionDecision", again)  # not a denied call: the session was given the lesson a moment ago
        self.assertIn(rule, again["additionalContext"])

    def test_nothing_of_the_command_line_or_of_its_output_is_kept(self):
        key = fake("sk-", "live-", "0123456789abcdefghij")
        self.says("Deploy to staging.")
        self.failed("DEPLOY_KEY=%s ./scripts/deploy.sh staging --token %s" % (key, key), "401 Unauthorized for key %s\nUse pnpm deploy." % key)
        self.failed("curl -H 'Authorization: Bearer %s' https://example.com/deploy" % key, "curl: (22) 401")
        self.failed("mytool s3cretword --password hunter2-hunter2", "boom")
        self.worked("mytool othersecretword")
        self.stops()
        kept = self.session_files()
        text = "".join(kept.values())
        for word in (key, "0123456789abcdefghij", "deploy", "staging", "Unauthorized", "Bearer", "example.com", "hunter2", "s3cretword", "othersecretword", "boom"):
            self.assertNotIn(word, text, word)
        for name, content in kept.items():
            for line in content.splitlines():
                self.assertRegex(line, r"^(turn:[0-9a-z_-]+|(fail|soft|lesson):[0-9a-f]{16}(:[a-z-]+[0-9]{0,2})?|ok:[0-9a-f]{16}|edit|rec|ran|asked|[0-9a-f]{16})$", name)
        self.assertEqual(self.files(), [])  # and nothing at all in the project's memory

    def test_a_subagent_gets_the_note_and_the_main_conversation_no_question_about_it(self):
        self.says("Run the tests.")
        self.assertEqual(self.failed("npm test", PNPM, agent_id="agent-7"), failures.ASK)
        self.assertEqual(self.failed("make build", "Error 1", code=2, agent_id="agent-7"), "")
        self.assertEqual(self.stops(), "")
        self.assertEqual(self.failed("npm test", PNPM), failures.ASK)  # the main conversation has not been asked yet

    def test_an_interrupted_command_and_other_tools_teach_nothing(self):
        self.says("Run the tests.")
        self.assertEqual(self.failed("npm test", PNPM, is_interrupt=True), "")
        self.assertEqual(self.failed("npm test", PNPM, tool_name="Read"), "")
        self.assertEqual(self.failed("npm test", PNPM, tool_input={"file_path": "x"}), "")
        self.assertEqual(self.stops(), "")


class FailOpenTest(HookCase):
    def test_with_no_place_for_notes_nothing_is_asked(self):
        a_file = self.write("a-file", "x")
        self.hook_env.update({"CLAUDE_PLUGIN_DATA": a_file, "TMPDIR": a_file})
        self.says("Run the tests.")
        self.assertEqual(self.failed("npm test", PNPM), "")
        self.assertEqual(self.failed("make build", "Error 1", code=2), "")
        self.worked("make build")
        self.assertEqual(self.stops(), "")

    def test_without_a_session_id_nothing_is_asked(self):
        for session in ("", None, 5):
            self.session = session
            self.assertEqual(self.failed("npm test", PNPM), "")
            self.assertEqual(self.stops(), "")

    def test_odd_input_is_answered_with_nothing(self):
        out = io.StringIO()
        env = {"PATH": "", "CLAUDE_PLUGIN_DATA": self.data}
        for stdin in ("", "not json", "[]", "{}", json.dumps({"tool_name": "Bash"}), json.dumps({"tool_name": "Bash", "tool_input": {"command": 5}, "error": 7, "session_id": "s"})):
            self.assertEqual(post_tool_use.run_failure(stdin, env, out), 0)
            self.assertEqual(post_tool_use.run(stdin, env, out), 0)
            self.assertEqual(stop.run(stdin, env, out), 0)
        self.assertEqual(out.getvalue(), "")

    def test_a_fault_never_reaches_the_session(self):
        real = failures.kind

        def broken(*_arguments):
            raise RuntimeError("boom")

        failures.kind = broken
        self.addCleanup(setattr, failures, "kind", real)
        self.assertEqual(self.failed("npm test", PNPM), "")
        real_open = failures.open_failures
        failures.open_failures = broken
        self.addCleanup(setattr, failures, "open_failures", real_open)
        self.assertEqual(self.stops(), "")

    def test_the_question_is_not_asked_when_it_cannot_be_noted_as_asked(self):
        import os

        if hasattr(os, "getuid") and os.getuid() == 0:
            self.skipTest("root can write anywhere")
        self.says("Build it.")
        self.failed("make build", "Error 1", code=2)
        os.chmod(os.path.join(self.data, "sessions", self.session + ".turn"), 0o400)
        self.assertEqual(self.stops(), "")  # asking without the note could ask again and again


if __name__ == "__main__":
    unittest.main()
