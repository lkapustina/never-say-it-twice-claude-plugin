"""The sh wrappers, run for real: bin/nsit and hooks/run.sh, with and without python3."""
import json
import os
import shutil
import subprocess
import sys
import unittest

from helpers import SOLUTION, WHY, ProjectCase

NSIT = os.path.join(SOLUTION, "bin", "nsit")
RUN = os.path.join(SOLUTION, "hooks", "run.sh")
NEEDED = ("dirname", "awk", "head")  # everything the wrappers use besides the shell and python3

SHELLS = [[shutil.which("sh")]] if shutil.which("sh") else []
if shutil.which("busybox"):
    SHELLS.append([shutil.which("busybox"), "sh"])


@unittest.skipUnless(SHELLS and all(shutil.which(tool) for tool in NEEDED), "needs sh, dirname, awk and head")
class WrapperCase(ProjectCase):
    def setUp(self):
        ProjectCase.setUp(self)
        # A PATH with the few tools the wrappers need and no python3 at all.
        self.bare = os.path.join(self.root, "bare-bin")
        os.makedirs(self.bare)
        for tool in NEEDED:
            os.symlink(shutil.which(tool), os.path.join(self.bare, tool))
        self.project = os.path.join(self.root, "project")
        os.makedirs(self.project)
        self.store.__init__(self.project)

    def sh(self, script, *argv, **options):
        python = options.get("python", True)
        env = {"PATH": os.environ["PATH"] if python else self.bare, "HOME": self.root, "USER": "tester"}
        env.update(options.get("env", {"CLAUDE_PROJECT_DIR": self.project}))
        done = subprocess.run(
            options.get("shell", SHELLS[0]) + [script] + list(argv),
            cwd=options.get("cwd", self.project),
            env=env,
            input=options.get("stdin", json.dumps({"cwd": self.project, "hook_event_name": "SessionStart", "source": "startup"})),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=60,
        )
        return done.returncode, done.stdout, done.stderr

    def two_entries(self):
        code, _out, err = self.sh(NSIT, "add", "--rule", "Use pnpm, not npm.", "--why", "The lockfile is pnpm's.", "--command", "npm install")
        self.assertEqual(code, 0, err)
        code, _out, err = self.sh(NSIT, "add", "--rule", "Freeze the API.", "--why", WHY, "--everywhere", "--until", "v2 ships")
        self.assertEqual(code, 0, err)
        code, _out, err = self.sh(NSIT, "retire", "freeze-api", "--why", "v2 shipped.")
        self.assertEqual(code, 0, err)


class WithPythonTest(WrapperCase):
    def test_the_command_writes_into_the_project(self):
        self.two_entries()
        self.assertEqual(self.files(), ["freeze-api.md", "use-pnpm-not-npm.md"])
        code, out, _err = self.sh(NSIT, "list")
        self.assertEqual((code, out), (0, "use-pnpm-not-npm  [commands: npm install]  Use pnpm, not npm.\n"))

    def test_exit_codes_reach_the_caller(self):
        self.two_entries()
        self.assertEqual(self.sh(NSIT, "add", "--rule", "use pnpm not npm", "--why", WHY, "--everywhere")[0], 3)
        self.assertEqual(self.sh(NSIT, "show", "no-such")[0], 5)
        self.assertEqual(self.sh(NSIT, "frobnicate")[0], 2)

    def test_arguments_with_quotes_and_spaces_arrive_whole(self):
        rule = "Don't say \"it's fine\"; check $HOME and `date` first."
        code, _out, err = self.sh(NSIT, "add", "--rule", rule, "--why", WHY, "--everywhere", "--id", "check-first")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.store.get("check-first").rule, rule)

    def test_the_hook_prints_the_index(self):
        self.two_entries()
        for shell in SHELLS:
            code, out, err = self.sh(RUN, "session-start", shell=shell)
            self.assertEqual((code, err), (0, ""))
            self.assertIn("1 entry agreed in earlier sessions", out)
            self.assertIn("- [commands: npm install] Use pnpm, not npm. Why: The lockfile is pnpm's.", out)
            self.assertNotIn("Freeze", out)

    def bash_call(self, command):
        return json.dumps({"cwd": self.project, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}})

    def test_the_hook_allows_one_nsit_command(self):
        for shell in SHELLS:
            code, out, err = self.sh(RUN, "pre-tool-use", shell=shell, stdin=self.bash_call("nsit add --rule 'Use pnpm.' --why 'x' --everywhere"))
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "allow")
            code, out, err = self.sh(RUN, "pre-tool-use", shell=shell, stdin=self.bash_call('"%s" list' % NSIT))
            self.assertEqual((code, err), (0, ""))
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_the_hook_allows_nothing_else(self):
        code, out, err = self.sh(RUN, "pre-tool-use", stdin=self.bash_call("nsit list && cat .env"))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(sorted(json.loads(out)["hookSpecificOutput"]), ["additionalContext", "hookEventName"])
        self.assertEqual(self.sh(RUN, "pre-tool-use", stdin=self.bash_call("ls -la")), (0, "", ""))
        self.assertEqual(self.sh(RUN, "pre-tool-use", stdin="not json"), (0, "", ""))
        self.assertEqual(self.sh(RUN, "pre-tool-use", stdin=""), (0, "", ""))

    def hook(self, name, **fields):
        """Run one hook through the wrapper, with a data folder as Claude Code gives a plugin one."""
        given = {"session_id": "session-1", "cwd": self.project}
        given.update(fields)
        env = {"CLAUDE_PROJECT_DIR": self.project, "CLAUDE_PLUGIN_DATA": os.path.join(self.root, "plugin-data")}
        code, out, err = self.sh(RUN, name, stdin=json.dumps(given), env=env)
        self.assertEqual((code, err), (0, ""))
        return json.loads(out)["hookSpecificOutput"] if out else {}

    def test_the_hook_brings_an_entry_up_when_it_applies(self):
        self.two_entries()
        code, _out, err = self.sh(NSIT, "add", "--rule", "Validate input with zod.", "--why", WHY, "--path", "src/api/**")
        self.assertEqual(code, 0, err)
        file = os.path.join(self.project, "src", "api", "users.ts")
        read = self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Read", tool_input={"file_path": file})
        self.assertEqual(sorted(read), ["additionalContext", "hookEventName"])
        self.assertIn("- [paths: src/api/**] Validate input with zod.", read["additionalContext"])
        self.assertEqual(self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Read", tool_input={"file_path": file}), {})
        run = self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "npm install left-pad"})
        self.assertEqual(run["permissionDecision"], "deny")
        self.assertIn("- [commands: npm install] Use pnpm, not npm.", run["permissionDecisionReason"])
        os.utime(os.path.join(self.root, "plugin-data", "sessions", "session-1.last"), (1, 1))  # a turn later
        self.assertEqual(self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "npm install left-pad"}), {})
        with open(os.path.join(self.root, "plugin-data", "sessions", "session-1.ids")) as handle:
            self.assertEqual(handle.read(), "validate-input-zod\nuse-pnpm-not-npm\n")
        # A compaction starts the list again.
        self.sh(
            RUN, "session-start", stdin=json.dumps({"session_id": "session-1", "cwd": self.project, "source": "compact"}),
            env={"CLAUDE_PROJECT_DIR": self.project, "CLAUDE_PLUGIN_DATA": os.path.join(self.root, "plugin-data")},
        )
        self.assertIn("additionalContext", self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Read", tool_input={"file_path": file}))

    def test_the_hooks_end_an_entry_whose_day_has_passed(self):
        entry = '---\nid: %s\nstatus: active\nrule: "%s"\nwhy: "The audit is running."\nwho: "Marta"\nwhen: 2026-11-01\napplies: everywhere\nuntil: "2026-11-05"\nsource: "chat"\n---\n'
        self.write("project/.never-say-it-twice/entries/no-deploys.md", entry % ("no-deploys", "No deploys."))
        code, out, err = self.sh(RUN, "session-start")
        self.assertEqual((code, err), (0, ""))
        self.assertIn('- "No deploys." Ended because its end date, 2026-11-05, has passed. (Marta, 2026-11-01; id: no-deploys)', out)
        self.assertIn("status: expired\n", self.read("no-deploys"))
        self.assertIn('ended_why: "Ended by the plugin: its end date, 2026-11-05, has passed."\n', self.read("no-deploys"))
        self.write("project/.never-say-it-twice/entries/no-merges.md", entry % ("no-merges", "No merges."))
        said = self.hook("user-prompt-submit", hook_event_name="UserPromptSubmit", prompt="Fix the header.")
        self.assertIn('- "No merges." Ended because its end date, 2026-11-05, has passed. (id: no-merges)', said["additionalContext"])
        self.assertIn("status: expired\n", self.read("no-merges"))

    def test_the_hook_adds_a_line_to_a_message_that_reads_like_a_decision(self):
        said = self.hook("user-prompt-submit", hook_event_name="UserPromptSubmit", prompt="From now on, use pnpm.")
        self.assertEqual(said["hookEventName"], "UserPromptSubmit")
        self.assertIn("record it with the `never-say-it-twice:remember` skill", said["additionalContext"])
        self.assertEqual(self.hook("user-prompt-submit", hook_event_name="UserPromptSubmit", prompt="Fix the header."), {})

    def test_the_hooks_ask_about_a_failed_command(self):
        failed = dict(hook_event_name="PostToolUseFailure", prompt_id="p-1", tool_name="Bash", is_interrupt=False)
        asked = self.hook("post-tool-use-failure", tool_input={"command": "npm test"}, error="Exit code 1\nError: this workspace uses pnpm", **failed)
        self.assertEqual(asked["hookEventName"], "PostToolUseFailure")
        self.assertIn("nsit add --source failure --command", asked["additionalContext"])
        self.assertEqual(self.hook("post-tool-use-failure", tool_input={"command": "make build"}, error="Exit code 2\nError 1", **failed), {})
        self.assertEqual(self.hook("post-tool-use-failure", tool_input={"command": "grep x y"}, error="Exit code 1", **failed), {})
        worked = dict(hook_event_name="PostToolUse", prompt_id="p-1", tool_name="Bash", tool_response={"stdout": "", "stderr": ""})
        self.assertEqual(self.hook("post-tool-use", tool_input={"command": "pnpm test"}, **worked), {})
        stop = self.hook("stop", hook_event_name="Stop", prompt_id="p-1", stop_hook_active=False)
        self.assertEqual(sorted(stop), ["additionalContext", "hookEventName"])
        self.assertEqual(stop["hookEventName"], "Stop")
        self.assertIn("`npm` failed in this turn in a way that looked like the wrong tool or a missing step for this project (`make` failed as well)", stop["additionalContext"])
        self.assertEqual(self.hook("stop", hook_event_name="Stop", prompt_id="p-1", stop_hook_active=True), {})
        self.assertEqual(self.hook("stop", hook_event_name="Stop", prompt_id="p-1", stop_hook_active=False), {})
        with open(os.path.join(self.root, "plugin-data", "sessions", "session-1.turn")) as handle:
            self.assertRegex(handle.read(), r"^turn:p-1\nlesson:[0-9a-f]{16}:npm\nfail:[0-9a-f]{16}:make\nran\nasked\n$")

    def test_a_command_for_an_entry_saved_in_this_session_is_not_held_back(self):
        argv = ["add", "--id", "venv-pytest", "--source", "failure", "--command", "pytest", "--rule", "Run the tests with .venv/bin/pytest.", "--why", "pytest is not on the PATH here."]
        code, out, err = self.sh(NSIT, *argv)
        self.assertEqual((code, err), (0, ""))
        said = self.hook("post-tool-use", hook_event_name="PostToolUse", prompt_id="p-1", tool_name="Bash", tool_input={"command": "nsit " + " ".join("'%s'" % word for word in argv)}, tool_response={"stdout": out, "stderr": "", "interrupted": False})
        self.assertEqual(said, {})
        other = self.hook("pre-tool-use", hook_event_name="PreToolUse", session_id="session-2", tool_name="Bash", tool_input={"command": "pytest -q"})
        self.assertEqual(other["permissionDecision"], "deny")  # another session could not know it
        here = self.hook("pre-tool-use", hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "pytest -q"})
        self.assertNotIn("permissionDecision", here)
        self.assertIn("Run the tests with .venv/bin/pytest.", here["additionalContext"])
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "plugin-data", "sessions")))[:3], ["session-1.ids", "session-1.last", "session-1.saved.venv-pytest.ids"])

    def test_the_hooks_see_a_failure_that_a_pipe_hides(self):
        worked = dict(hook_event_name="PostToolUse", prompt_id="p-2", tool_name="Bash")
        output = {"stdout": "/usr/bin/python: No module named pytest", "stderr": "", "interrupted": False, "isImage": False, "noOutputExpected": False}
        said = self.hook("post-tool-use", tool_input={"command": "python -m pytest 2>&1 | tail -20"}, tool_response=output, **worked)
        self.assertEqual(said["hookEventName"], "PostToolUse")
        self.assertIn("nsit add --source failure --command", said["additionalContext"])
        self.assertEqual(self.hook("post-tool-use", tool_input={"command": "cat build.log | tail"}, tool_response=output, **worked), {})  # only read
        self.assertEqual(self.hook("post-tool-use", tool_input={"command": "python -m pytest --version"}, tool_response=output, **worked), {})  # nothing hidden
        with open(os.path.join(self.root, "plugin-data", "sessions", "session-1.turn")) as handle:
            self.assertRegex(handle.read(), r"^turn:p-2\nlesson:[0-9a-f]{16}:python\nok:[0-9a-f]{16}\n$")  # the plain call ended well: it works now

    def test_the_hook_blocks_what_breaks_a_rule_until_the_person_lifts_it(self):
        code, _out, err = self.sh(NSIT, "add", "--id", "no-edits", "--rule", "Never edit generated/ by hand.", "--why", WHY, "--breaks-path", "generated/**", "--instead", "Run make gen.", "--block")
        self.assertEqual(code, 0, err)
        file = os.path.join(self.project, "generated", "api.ts")
        edit = dict(hook_event_name="PreToolUse", tool_name="Edit", tool_input={"file_path": file, "old_string": "a", "new_string": "b"})
        said = self.hook("user-prompt-submit", hook_event_name="UserPromptSubmit", prompt_id="p-1", prompt="Fix the typo in the generated client.")
        self.assertEqual(said, {})
        denied = self.hook("pre-tool-use", prompt_id="p-1", **edit)
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("Rule: Never edit generated/ by hand.\nWhy: " + WHY + "\nInstead: Run make gen.\n", denied["permissionDecisionReason"])
        unblock = dict(hook_event_name="PreToolUse", tool_name="Bash", tool_input={"command": "nsit unblock no-edits --why 'Ada said so.'"})
        self.assertEqual(self.hook("pre-tool-use", prompt_id="p-1", **unblock)["permissionDecision"], "deny")
        said = self.hook("user-prompt-submit", hook_event_name="UserPromptSubmit", prompt_id="p-2", prompt="Yes, lift the block.")
        self.assertIn("`nsit unblock <id> --why '...'` lifts the block", said["additionalContext"])
        self.assertEqual(self.hook("pre-tool-use", prompt_id="p-2", **unblock)["permissionDecision"], "allow")
        code, _out, err = self.sh(NSIT, "unblock", "no-edits", "--why", "Ada said so.")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.hook("pre-tool-use", prompt_id="p-2", **edit), {})  # lifted at the person's word in this turn
        reminder = self.hook("pre-tool-use", prompt_id="p-9", session_id="session-2", **edit)  # a reminder again in a later session, once
        self.assertIn("as a reminder", reminder["permissionDecisionReason"])
        os.utime(os.path.join(self.root, "plugin-data", "sessions", "session-2.held.last"), (1, 1))  # a turn later
        self.assertEqual(self.hook("pre-tool-use", prompt_id="p-9", session_id="session-2", **edit), {})

    def test_an_unknown_hook_does_nothing(self):
        self.assertEqual(self.sh(RUN, "some-later-hook"), (0, "", ""))
        self.assertEqual(self.sh(RUN), (0, "", ""))

    def test_the_wrappers_work_from_any_folder_and_through_a_path_with_spaces(self):
        copy = os.path.join(self.root, "my plugins", "never say it twice")
        shutil.copytree(SOLUTION, copy, ignore=shutil.ignore_patterns("__pycache__", "tests"))
        code, out, err = self.sh(os.path.join(copy, "bin", "nsit"), "list", cwd=self.root)
        self.assertEqual((code, out, err), (0, "no entries yet\n", ""))
        code, out, err = self.sh(os.path.join(copy, "hooks", "run.sh"), "session-start", cwd=self.root)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Nothing is stored for this project yet.", out)

    def test_python_is_started_isolated(self):
        # A module planted in the project must not be imported instead of the standard library.
        self.write("project/json.py", "raise SystemExit('planted module was imported')\n")
        self.write("project/nsit/__init__.py", "raise SystemExit('planted package was imported')\n")
        code, out, err = self.sh(RUN, "session-start", env={"CLAUDE_PROJECT_DIR": self.project, "PYTHONPATH": self.project})
        self.assertEqual((code, err), (0, ""))
        self.assertIn("# Project memory", out)


class WithoutPythonTest(WrapperCase):
    def test_the_session_still_gets_the_stored_entries(self):
        self.two_entries()
        for shell in SHELLS:
            code, out, err = self.sh(RUN, "session-start", python=False, shell=shell)
            self.assertEqual((code, err), (0, ""))
            self.assertTrue(out.startswith("# Project memory (never-say-it-twice)\n"))
            self.assertIn("Python 3.8 or newer was not found", out)
            self.assertIn('- use-pnpm-not-npm\n  rule: "Use pnpm, not npm."\n  why: "The lockfile is pnpm\'s."\n', out)
            self.assertIn('  applies: scoped\n  commands: ["npm install"]\n', out)
            self.assertNotIn("freeze-api", out)  # retired
            self.assertIn('"By hand" in the never-say-it-twice:remember skill', out)
            self.assertLessEqual(len(out), 9000)

    def test_an_empty_project(self):
        code, out, err = self.sh(RUN, "session-start", python=False)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Nothing is stored for this project yet.", out)

    def test_hand_written_and_odd_files(self):
        self.write("project/.never-say-it-twice/entries/by-hand.md", "---\nid: by-hand\nstatus: active\nrule: Use tabs\nwhy: make needs them\n---\n\nrule: this line is in the notes, not the header\n")
        self.write("project/.never-say-it-twice/entries/README.md", "# not an entry\nstatus: active\nrule: nope\n")
        code, out, _err = self.sh(RUN, "session-start", python=False)
        self.assertEqual(code, 0)
        self.assertIn("- by-hand\n  rule: Use tabs\n  why: make needs them\n", out)
        self.assertNotIn("nope", out)
        self.assertNotIn("in the notes", out)

    def test_the_output_stays_under_the_cap(self):
        for number in range(200):
            self.write("project/.never-say-it-twice/entries/rule-%03d.md" % number, "---\nstatus: active\nrule: Rule %d %s\nwhy: because\n---\n" % (number, "x" * 80))
        code, out, _err = self.sh(RUN, "session-start", python=False)
        self.assertEqual(code, 0)
        self.assertLessEqual(len(out), 9000)

    def test_the_shell_finds_the_same_store_as_python(self):
        self.two_entries()
        os.makedirs(os.path.join(self.project, ".git"))
        inside = os.path.join(self.project, "packages", "api")
        os.makedirs(inside)
        env = {"CLAUDE_PROJECT_DIR": inside}
        with_python = self.sh(RUN, "session-start", env=env, cwd=inside)[1]
        without = self.sh(RUN, "session-start", env=env, cwd=inside, python=False)[1]
        self.assertIn("Use pnpm, not npm.", with_python)
        self.assertIn("Use pnpm, not npm.", without)
        shutil.rmtree(os.path.join(self.project, ".git"))  # no repository: a store above is not used
        self.assertIn("Nothing is stored", self.sh(RUN, "session-start", env=env, cwd=inside)[1])
        self.assertIn("Nothing is stored", self.sh(RUN, "session-start", env=env, cwd=inside, python=False)[1])

    def test_the_write_command_says_what_to_do_instead(self):
        code, out, err = self.sh(NSIT, "add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", python=False)
        self.assertEqual((code, out), (127, ""))
        self.assertIn("Python 3.8 or newer was not found", err)
        self.assertIn('"By hand" in the never-say-it-twice:remember skill', err)
        self.assertEqual(self.files(), [])

    def test_a_python_that_is_too_old_counts_as_missing(self):
        old = os.path.join(self.bare, "python3")
        with open(old, "w") as handle:
            handle.write("#!/bin/sh\nexit 1\n")  # what `python3 -c '...version check...'` does on 3.7
        os.chmod(old, 0o755)
        code, out, _err = self.sh(RUN, "session-start", python=False)
        self.assertEqual(code, 0)
        self.assertIn("Python 3.8 or newer was not found", out)
        self.assertEqual(self.sh(NSIT, "list", python=False)[0], 127)

    def test_a_python_that_is_called_python_will_do(self):
        os.symlink(sys.executable, os.path.join(self.bare, "python"))  # no python3 on the PATH, but a `python` that is new enough
        code, out, err = self.sh(NSIT, "add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", python=False)
        self.assertEqual((code, err), (0, ""))
        code, out, err = self.sh(RUN, "session-start", python=False)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("- Use pnpm. Why: " + WHY, out)
        self.assertNotIn("was not found", out)

    def test_python3_comes_first_and_an_old_one_is_passed_over(self):
        def program(name, text):
            path = os.path.join(self.bare, name)
            with open(path, "w") as handle:
                handle.write("#!/bin/sh\n" + text + "\n")
            os.chmod(path, 0o755)

        program("python3", "exit 1")  # too old: what the version check gets from it
        os.symlink(sys.executable, os.path.join(self.bare, "python"))
        self.assertEqual(self.sh(NSIT, "list", python=False)[0], 0)
        os.unlink(os.path.join(self.bare, "python"))
        program("python3", 'exec %s "$@"' % sys.executable)  # a good python3 is taken, and python is not asked
        program("python", "echo wrong-one; exit 1")
        code, out, _err = self.sh(NSIT, "list", python=False)
        self.assertEqual(code, 0)
        self.assertNotIn("wrong-one", out)

    def test_other_hooks_do_nothing(self):
        self.assertEqual(self.sh(RUN, "some-later-hook", python=False), (0, "", ""))
        call = json.dumps({"cwd": self.project, "tool_name": "Bash", "tool_input": {"command": "nsit list"}})
        self.assertEqual(self.sh(RUN, "pre-tool-use", python=False, stdin=call), (0, "", ""))
        said = json.dumps({"cwd": self.project, "session_id": "s", "prompt": "From now on, use pnpm."})
        self.assertEqual(self.sh(RUN, "user-prompt-submit", python=False, stdin=said), (0, "", ""))
        failed = json.dumps({"cwd": self.project, "session_id": "s", "tool_name": "Bash", "tool_input": {"command": "npm test"}, "error": "Exit code 127"})
        self.assertEqual(self.sh(RUN, "post-tool-use-failure", python=False, stdin=failed), (0, "", ""))
        self.assertEqual(self.sh(RUN, "post-tool-use", python=False, stdin=failed), (0, "", ""))
        self.assertEqual(self.sh(RUN, "stop", python=False, stdin=json.dumps({"cwd": self.project, "session_id": "s"})), (0, "", ""))


@unittest.skipUnless(SHELLS, "needs sh")
class SyntaxTest(unittest.TestCase):
    def test_the_shell_files_parse(self):
        for path in (NSIT, RUN, os.path.join(SOLUTION, "lib", "find-python.sh")):
            for shell in SHELLS:
                done = subprocess.run(shell + ["-n", path], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
                self.assertEqual((done.returncode, done.stdout), (0, ""), path)

    def test_the_commands_are_executable(self):
        self.assertTrue(os.access(NSIT, os.X_OK))
        self.assertTrue(os.access(RUN, os.X_OK))


if __name__ == "__main__":
    unittest.main()
