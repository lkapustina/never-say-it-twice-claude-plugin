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


MAKE_FAILED = (
    "RuntimeError: the test database is missing: .cache/testdb.json\n\n"
    "----------------------------------------------------------------------\nRan 2 tests in 0.001s\n\n"
    "FAILED (errors=2)\nmake: *** [Makefile:5: test] Error 1"
)
MAKE_PASSED = "test database created in .cache/\n----------------------------------------------------------------------\nRan 2 tests in 0.000s\n\nOK"
NO_PYTEST = "/usr/bin/python: No module named pytest"


def hidden(command, output):
    return [" ".join(program.words) for program in failures.hidden_failure(command, output)]


class HiddenFailureTest(unittest.TestCase):
    def test_which_programs_a_line_hides(self):
        for command, wanted in (
            ("make test 2>&1 | tail -20", ["make test"]),
            ("make test | tee test.log", ["make test"]),
            ("make test || true", ["make test"]),
            ('make test; echo "exit=$?"', ["make test"]),
            ("make setup && make test 2>&1 | tail -20", ["make test"]),  # had `make setup` failed, the line would have
            ("make setup; make test 2>&1 | tail -20", ["make setup", "make test"]),
            ("cd api && npm test 2>&1 | tail -30", ["npm test"]),
            ("npm run lint && npm run build || echo failed", ["npm run lint", "npm run build"]),
            ("python manage.py test > out.txt 2>&1\ntail -20 out.txt", ["python"]),  # kept as its plain first words
            ("make test 2>&1 | grep -v 'a | b; c'", ["make test"]),  # what stands in quotes is no operator
            ("make setup && make test", []),  # nothing is hidden: the exit code is the last program's
            ("make test", []),
            ("echo start; make test", []),
            ("cat build.log | tail", []),  # only reading
            ('grep -rn "No module named" .', []),
            ("git log | head", []),
            ("docker logs api 2>&1 | tail -20", []),
            ("journalctl -u app | tail", []),
            ("for f in a b; do python $f; done", ["python"]),
        ):
            self.assertEqual([" ".join(program.words) for program in failures.hidden_programs(command)], wanted, command)

    def test_a_sign_that_only_a_failed_program_prints(self):
        for command, output, wanted in (
            ("make test 2>&1 | tail -20", MAKE_FAILED, ["make test"]),
            ("make setup && make test 2>&1 | tail -20", MAKE_FAILED, ["make test"]),
            ("make setup; make test 2>&1 | tail -20", MAKE_FAILED, ["make test"]),  # the sign names the target
            ("make test || true", "make: *** No rule to make target 'test'.  Stop.", ["make test"]),
            ("python -m pytest 2>&1 | tail -n 60", NO_PYTEST, ["python"]),
            ("cd api && pytest 2>&1 | tail -5", "/bin/bash: line 1: pytest: command not found", ["pytest"]),
            ("cd api; pytest | tail -5", "sh: 1: pytest: not found", ["pytest"]),
            ("npm test 2>&1 | tail -30", 'npm error Missing script: "test"\nnpm error\nnpm error To see a list of scripts, run:\nnpm error   npm run', ["npm test"]),
            ("npm run build 2>&1 | tail", "npm ERR! code ELIFECYCLE\nnpm ERR! errno 1", ["npm run build"]),
            ("pnpm test | tail", " ERR_PNPM_NO_SCRIPT  Missing script: test", ["pnpm test"]),
            ("python3 -m unittest discover -s tests -v 2>&1 | tail -n 60", "test_a ... ERROR\n\nFAILED (errors=2)", ["python3"]),
            ("pytest -q 2>&1 | tee test.log", "FAILED tests/test_parse.py::test_empty - ValueError\n1 failed, 5 passed in 0.09s", ["pytest"]),
            ("python run.py | tee out.log", 'Traceback (most recent call last):\n  File "run.py", line 3, in <module>\n    main()\nKeyError: \'x\'', ["python"]),
            ("cargo test 2>&1 | tee build.log", "error: could not find `Cargo.toml` in `/work/api` or any parent directory", ["cargo test"]),
            ("psql -d app_test -f schema.sql 2>&1 | tail", 'psql: error: connection to server on socket "/var/run/x" failed: No such file or directory\n\tIs the server running locally?', ["psql"]),
            ('go build ./... || echo "build failed"', "# example.com/svc\ncmd/main.go:19:2: undefined: loadConfig\nbuild failed", ["go build"]),
            ('./scripts/check.sh || echo "check failed"', "something\ncheck failed", ["check.sh"]),
            ('./scripts/deploy.sh staging; echo "exit=$?"', "deploying\nexit=3", ["deploy.sh staging"]),
            ("git pull 2>&1 | tail -3", "fatal: not a git repository (or any of the parent directories): .git", ["git pull"]),
            ("yarn test 2>&1 | tail -20", 'yarn run v1.22.19\nerror Command "test" not found.\ninfo Visit https://yarnpkg.com/en/docs/cli/run for documentation about this command.', ["yarn test"]),
            ("php artisan test | tail -20", "Could not open input file: artisan", ["php artisan test"]),
            ("docker compose exec web pytest 2>&1 | tail -20", 'service "web" is not running', ["docker compose exec"]),
            ("bundle exec rspec 2>&1 | tail -20", "Finished in 0.08 seconds (files took 1.21 seconds to load)\n12 examples, 1 failure", ["bundle exec rspec"]),
            ("alembic upgrade head 2>&1 | tail -20", 'sqlalchemy.exc.OperationalError: (psycopg2.OperationalError) connection refused\n\tIs the server running?\n\n(Background on this error at: https://sqlalche.me/e/20/e3q8)', ["alembic upgrade head"]),
        ):
            self.assertEqual(hidden(command, output), wanted, command)

    def test_the_bare_words_are_no_sign(self):
        for command, output in (
            ("make test 2>&1 | tail -20", MAKE_PASSED),
            ("npm test 2>&1 | tail -5", "Tests:       12 passed, 12 total\nnpm warn deprecated inflight@1.0.6: This module is not supported"),
            ("pytest -q 2>&1 | tail -5", "tests/test_errors.py::test_error_handling PASSED\ntests/test_errors.py::test_failed_login PASSED\n8 passed, 2 warnings in 0.31s"),
            ("pip install -r requirements.txt 2>&1 | tail -3", "ERROR: pip's dependency resolver does not currently take into account all the packages that are installed.\nSuccessfully installed requests-2.32.3"),
            ("npm install 2>&1 | tail -4", "added 212 packages in 4s\n\n3 vulnerabilities (1 moderate, 2 high)\nRun `npm audit fix` to fix them."),
            ("make lint && make test 2>&1 | tail -10", "flake8 src tests\nsrc/util.py:42:80: E501 line too long (92 > 79 characters)\npytest -q\n8 passed in 0.14s"),
            ("cargo build 2>&1 | tail -3", "warning: unused variable: `x`\nwarning: `api` (bin) generated 1 warning\n    Finished dev [unoptimized] target(s) in 1.2s"),
            ("make test 2>&1 | tail -5", "ERROR:app.retry:connection refused, retrying (1/3)\nINFO:app.retry:connected\nRan 4 tests in 0.2s\n\nOK"),
            ("npm run lint 2>&1 | tail -4", "  9:1  warning  Unexpected console statement  no-console\n\n✖ 1 problem (0 errors, 1 warning)"),
            ('make test; echo "exit=$?"', "OK\nexit=0"),
            # A linter's findings are printed the same when it is set up not to fail.
            ("make lint; make test 2>&1 | tail -15", "ruff check . --exit-zero\napp/legacy.py:14:5: E722 Do not use bare `except`\nFound 1 error.\npytest -q\n6 passed in 0.18s"),
            ("npx eslint . || true; npm test 2>&1 | tail -6", "  10:1  error  'module' is not defined  no-undef\n\n✖ 1 problem (1 error, 0 warnings)\n\nTests:       27 passed, 27 total"),
            ("mypy . || true; pytest -q 2>&1 | tail -3", "app/legacy.py:22: error: Missing return statement  [return]\nFound 1 error in 1 file (checked 18 source files)\n21 passed in 0.58s"),
            ("make test || true", ""),
        ):
            self.assertEqual(hidden(command, output), [], command)

    def test_what_a_passing_run_prints_about_its_tests_is_no_sign(self):
        for command, output in (
            ("npm test 2>&1 | tail -20", " PASS  src/cli.test.js\n  ✓ rejects an invalid option (3 ms)\n  ✓ prints an error for an unknown command (1 ms)\n\nTests:       2 passed, 2 total"),
            ("make test 2>&1 | tail -20", "An unknown option is rejected. ... ok\nUnknown option -x ... ok\n\n" + "-" * 70 + "\nRan 2 tests in 0.001s\n\nOK"),
            ("make check 2>&1 | tail", "help: unknown commands are listed with --all\nall checks passed"),
            ("make check 2>&1 | tail", "help: unknown commands are listed with --all\nchecking docs"),  # no failed program says it this way
            ("npm test 2>&1 | tail -3", "  ✓ rejects an invalid option (3 ms)\n  ✓ prints an error for an unknown command (1 ms)"),  # cut off above the summary
            ("pytest -q 2>&1 | tail -4", "error: unknown option '--fast'\n....\n4 passed in 0.02s"),  # printed by a test; the run passed
            ("go test ./... 2>&1 | tail -3", "unknown flag: --x\nok  \texample.com/cli\t0.012s"),
        ):
            self.assertEqual(hidden(command, output), [], command)
            self.assertNotEqual(failures.hidden_programs(command), [], command)

    def test_a_program_that_was_called_the_wrong_way_says_so_itself(self):
        for command, output, wanted in (
            ("mytool --fast 2>&1 | tail", "error: unknown option '--fast'\nUsage: mytool [options]", ["mytool"]),
            ("python manage.py tset | tail", "Unknown command: 'tset'. Did you mean test?\nType 'manage.py help' for usage.", ["python"]),
            ("git psuh 2>&1 | tail -3", "git: 'psuh' is not a git command. See 'git --help'.", ["git psuh"]),
            ("./run.py -x 2>&1 | tail", "usage: run.py [-h]\nrun.py: error: unrecognized arguments: -x", ["run.py"]),
            ("docker compose upp 2>&1 | tail", 'unknown docker command: "compose upp"', ["docker compose upp"]),
            ("mytool sync -q | tail", "mytool: invalid option -- 'q'", ["mytool sync"]),
            ("kubectl apply -q -f k8s/ 2>&1 | tail", "error: unknown shorthand flag: 'q' in -q", ["kubectl apply"]),
        ):
            self.assertEqual(hidden(command, output), wanted, command)
            self.assertEqual(failures.kind(output, command), "lesson", command)

    def test_text_that_is_only_read_is_no_failure(self):
        for command in ("cat build.log | tail", 'grep -rn "No module named" . | head', "git log | head", "docker logs api 2>&1 | tail -20", "tail -50 logs/app.log | grep -i error", "zcat old.log.gz | head"):
            for output in (MAKE_FAILED, NO_PYTEST, "npm ERR! code ELIFECYCLE", "fatal: bad object"):
                self.assertEqual(hidden(command, output), [], command)

    def test_a_line_that_hides_nothing_is_not_looked_at(self):
        self.assertEqual(hidden("make setup && make test", MAKE_FAILED), [])
        self.assertEqual(hidden("make test", MAKE_FAILED), [])

    def test_the_program_of_the_lesson_is_never_the_one_that_only_passes_text_on(self):
        for command in ("make test 2>&1 | tail -20", "make test 2>&1 | head -40", "make test 2>&1 | grep -v DEBUG", "make test 2>&1 | tee build.log", "make test 2>&1 | cat"):
            self.assertEqual(hidden(command, MAKE_FAILED), ["make test"], command)


class HiddenFailureHookTest(HookCase):
    def test_a_failure_behind_a_pipe_is_a_failure_like_any_other(self):
        # Every failing call is piped: `make test` misses its database, `make setup` makes it.
        self.says("Run the tests.")
        self.assertEqual(self.worked("make test 2>&1 | tail -20", MAKE_FAILED), {})  # reads like the code's own report: no note now
        self.assertRegex(self.session_files()[self.session + ".turn"], r"\nsoft:[0-9a-f]{16}:make\n$")
        self.assertEqual(self.worked("make setup && make test 2>&1 | tail -20", MAKE_PASSED), {})  # no sign: it works now
        self.assertRegex(self.session_files()[self.session + ".turn"], r"\nsoft:[0-9a-f]{16}:make\nok:[0-9a-f]{16}\n$")
        self.assertEqual(self.stops(), failures.ASK_AT_THE_END % "`make`")  # it worked again and no file was edited
        self.assertEqual(self.stops(), "")

    def test_a_hidden_failure_that_reads_like_a_lesson_gets_the_note_with_the_result(self):
        self.says("Run pytest.")
        said = self.worked("python -m pytest 2>&1 | tail -n 60", NO_PYTEST)
        self.assertEqual(said.get("additionalContext"), failures.ASK)
        self.assertEqual(self.worked("python -m pytest -q 2>&1 | tail", NO_PYTEST), {})  # the same program: asked already
        self.assertEqual(self.worked("make test 2>&1 | tail -20", MAKE_FAILED), {})
        self.assertEqual(self.worked("make setup && make test 2>&1 | tail -20", MAKE_PASSED), {})
        self.assertEqual(self.stops(), failures.ASK_FIRMLY % ("`python`", " (`make` failed as well)"))

    def test_recording_settles_it_and_a_fixed_bug_too(self):
        self.says("Run the tests.")
        self.worked("make test 2>&1 | tail -20", MAKE_FAILED)
        self.worked("make setup && make test 2>&1 | tail -20", MAKE_PASSED)
        self.worked("nsit add --source failure --command 'make test' --rule 'Run make setup before make test.' --why 'The test database is made by it.'")
        self.assertEqual(self.stops(), "")
        self.says("Fix the test.")
        self.worked("make test 2>&1 | tail -20", MAKE_FAILED)
        self.after("Edit", file_path=self.path("src/app.py"), old_string="a", new_string="b")
        self.worked("make test 2>&1 | tail -20", MAKE_PASSED)
        self.assertEqual(self.stops(), "")  # a file was edited and then it worked: the code was at fault

    def test_a_green_run_whose_tests_speak_of_unknown_options_gets_no_note(self):
        self.says("Run the tests.")
        self.assertEqual(self.worked("npm test 2>&1 | tail -20", " PASS  src/cli.test.js\n  ✓ rejects an invalid option (3 ms)\n  ✓ prints an error for an unknown command (1 ms)\n\nTests:       2 passed, 2 total"), {})
        self.assertEqual(self.worked("make test 2>&1 | tail -20", "An unknown option is rejected. ... ok\n\nRan 2 tests in 0.001s\n\nOK"), {})
        self.assertEqual(self.worked("make check 2>&1 | tail", "help: unknown commands are listed with --all\nall checks passed"), {})
        self.assertEqual(self.stops(), "")
        self.assertNotRegex("".join(self.session_files().values()), r"(fail|soft|lesson):")

    def test_a_good_call_and_a_call_that_only_reads_change_nothing(self):
        self.says("Look at the log.")
        self.assertEqual(self.worked("make test 2>&1 | tail -20", MAKE_PASSED), {})
        self.assertEqual(self.worked("cat build.log | tail", MAKE_FAILED), {})
        self.assertEqual(self.worked('grep -rn "No module named" .', NO_PYTEST), {})
        self.assertEqual(self.worked("make setup && make test", MAKE_FAILED), {})  # no exit code is hidden there
        self.assertEqual(self.stops(), "")
        self.assertNotIn("soft:", "".join(self.session_files().values()))

    def test_nothing_of_the_output_is_kept(self):
        key = fake("sk-", "live-", "0123456789abcdefghij")
        self.says("Deploy.")
        self.worked("./scripts/deploy.sh --token %s 2>&1 | tail" % key, "401 Unauthorized for key %s\nbash: line 3: pnpm: command not found" % key)
        self.worked("mytool s3cretword | tail", "Traceback (most recent call last):\n  File \"x.py\", line 1, in <module>\nKeyError: 'hunter2-hunter2'")
        text = "".join(self.session_files().values())
        for word in (key, "0123456789abcdefghij", "deploy", "Unauthorized", "s3cretword", "hunter2", "KeyError", "pnpm"):
            self.assertNotIn(word, text, word)
        for name, content in self.session_files().items():
            for line in content.splitlines():
                self.assertRegex(line, r"^(turn:[0-9a-z_-]+|(fail|soft|lesson):[0-9a-f]{16}(:[a-z-]+[0-9]{0,2})?|ok:[0-9a-f]{16}|edit|rec|ran|asked|[0-9a-f]{16})$", name)
        self.assertEqual(self.files(), [])

    def test_a_subagent_gets_the_note_and_leaves_no_question(self):
        self.says("Run pytest.")
        said = self.worked("python -m pytest 2>&1 | tail", NO_PYTEST, agent_id="agent-7")
        self.assertEqual(said.get("additionalContext"), failures.ASK)
        self.assertEqual(self.stops(), "")

    def test_what_is_not_as_expected_is_passed_over(self):
        from nsit import post_tool_use

        self.says("Run it.")
        for response in (None, "text", [], {"stdout": None}, {"stdout": MAKE_FAILED, "interrupted": True}):
            call = self.call("PostToolUse", tool_name="Bash", tool_input={"command": "make test | tail"}, tool_response=response, tool_use_id="toolu_01")
            self.assertEqual(self._answer(post_tool_use.run, call, "PostToolUse"), {})
        self.assertEqual(self.stops(), "")


class AskTest(HookCase):
    def test_a_failure_that_reads_like_a_lesson_gets_a_note_once_per_program(self):
        note = self.failed("npm test", PNPM)
        self.assertEqual(note, failures.ASK)
        self.assertIn("nsit add --source failure --command", note)
        self.assertIn('Right: "Run make setup before make test." Wrong: "If make test fails, run make setup."', note)
        self.assertIn("When more than one thing failed on the way, the rule is the whole working way from the start.", note)
        self.assertIn("If the code was at fault, or it was a one-off, record nothing.", note)
        for text in (failures.ASK, failures.ASK_AT_THE_END, failures.ASK_FIRMLY):  # every command that failed, not only the first
            self.assertIn("Give `--command` once for each command that failed on the way, not only the first (`--command 'pytest' --command 'make test'`)", text)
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
