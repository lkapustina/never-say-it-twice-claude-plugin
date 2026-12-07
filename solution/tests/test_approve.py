"""The PreToolUse hook: nsit runs without a prompt only when the Bash call is one nsit command."""
import io
import json
import os
import shutil
import subprocess
import unittest

from helpers import SOLUTION, ProjectCase

from nsit import approve, pre_tool_use

OURS = os.path.join(SOLUTION, "bin", "nsit")
ALLOW = {"permissionDecision": "allow", "permissionDecisionReason": approve.REASON}
ALONE = {"additionalContext": approve.ALONE}


SHELLS = [shell for shell in (shutil.which(name) for name in ("sh", "bash", "zsh", "dash")) if shell]


class OneCommandTest(unittest.TestCase):
    LINES = (
        ("nsit list", ["nsit", "list"]),
        ("  nsit   list --all\n", ["nsit", "list", "--all"]),
        ("nsit add --rule 'Use pnpm; never npm | yarn && $(x) `y` > z' --everywhere", ["nsit", "add", "--rule", "Use pnpm; never npm | yarn && $(x) `y` > z", "--everywhere"]),
        ("nsit add --why 'The lockfile is pnpm'\\''s.'", ["nsit", "add", "--why", "The lockfile is pnpm's."]),
        ('nsit add --why "it\'s \\"ours\\" \\\\ now; ok"', ["nsit", "add", "--why", 'it\'s "ours" \\ now; ok']),
        ("nsit add --rule 'a' \\\n         --why 'b'", ["nsit", "add", "--rule", "a", "--why", "b"]),
        ("nsit add --rule 'two\nlines'", ["nsit", "add", "--rule", "two\nlines"]),
        ("nsit add --task release\\ day --until ''", ["nsit", "add", "--task", "release day", "--until", ""]),
        ("nsit show use-pnpm_2 --x=a/b.c,d:e@f%g+h", ["nsit", "show", "use-pnpm_2", "--x=a/b.c,d:e@f%g+h"]),
        ("'nsit' list", ["nsit", "list"]),
        ("nsit list 2>&1", ["nsit", "list"]),
        ("", []),
    )

    def test_words_are_split_as_the_shell_splits_them(self):
        for line, words in self.LINES:
            self.assertEqual(approve.one_command(line), words, line)

    @unittest.skipUnless(SHELLS, "needs a shell")
    def test_real_shells_split_the_same_way(self):
        # In each shell, `nsit` is a function that prints the words it was started with.
        for shell in SHELLS:
            for line, words in self.LINES:
                if not words:
                    continue
                script = "nsit() { printf '%s\\0' nsit \"$@\"; }\n" + line
                done = subprocess.run([shell, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
                self.assertEqual(done.stdout.decode("utf-8").split("\0")[:-1], words, "%s: %s %s" % (shell, line, done.stderr))

    def test_anything_more_than_one_plain_command_is_none(self):
        for line in (
            "nsit list; rm -rf build",
            "nsit list && echo done",
            "nsit list || true",
            "nsit list | head -5",
            "nsit list &",
            "nsit list\nrm -rf build",
            "nsit list > out.txt",
            "nsit list >> out.txt",
            "nsit list 2> errors.txt",
            "nsit list 2>&1 | tee log",
            "nsit list 2>&1 extra",
            "2>&1",
            "nsit show < .env",
            "nsit add --rule $(cat .env)",
            'nsit add --rule "$(cat .env)"',
            'nsit add --rule "`cat .env`"',
            "nsit add --rule `cat .env`",
            "nsit add --rule $SECRET",
            'nsit add --rule "$SECRET"',
            'nsit add --rule "${SECRET}"',
            "nsit add --rule $'a\\nb'",
            "(nsit list)",
            "{ nsit list; }",
            "nsit list <(cat .env)",
            "nsit add --path src/**",
            "nsit add --path src/?.py",
            "nsit add --path src/[ab].py",
            "nsit --roo{t,} /tmp list",
            "nsit --root ~/elsewhere list",
            "nsit show =ls",
            "nsit list # then something",
            "nsit add --rule 'never closed",
            'nsit add --rule "never closed',
            "nsit list \\",
            "nsit list\r",
            "nsit add --rule a b",
        ):
            self.assertIsNone(approve.one_command(line), line)


class DecideTest(ProjectCase):
    def decide(self, command, path=""):
        return approve.decide(command, self.root, {"PATH": path}, OURS)

    def test_one_nsit_command_is_allowed(self):
        for command in (
            "nsit list",
            "nsit",
            "nsit --help",
            "nsit add --rule 'Run the tests with pnpm test, never npm test.' \\\n         --why 'The lockfile is pnpm'\\''s and npm rewrites it.' \\\n         --command 'npm test'",
            "nsit retire leave-pricing-page-alone --why 'The redesign branch was merged; see $PR.'",
            "nsit list --all 2>&1",
            '"%s" list' % OURS,
            "%s show use-pnpm" % OURS,
        ):
            self.assertEqual(self.decide(command), ALLOW, command)

    def test_nsit_with_anything_around_it_is_not_allowed_and_claude_is_told_why(self):
        for command in (
            "nsit list | head -5",
            "nsit add --rule 'a' --why 'b' --everywhere && nsit list",
            "nsit add --rule 'a' --why 'b' --everywhere || \"%s\" add --rule 'a' --why 'b' --everywhere" % OURS,
            "cd web && nsit list",
            "nsit list; cat .env",
            "nsit add --rule \"$(cat .env)\" --why 'b' --everywhere",
            "nsit list > /tmp/entries.txt",
            "nsit add --rule 'a' --why 'b' --path src/**",
            '"%s" list | head' % OURS,
        ):
            self.assertEqual(self.decide(command), ALONE, command)

    def test_other_commands_get_no_answer(self):
        for command in (
            "ls -la",
            "git status",
            "cat solution/bin/nsit",
            "cat solution/bin/nsit | head",
            "echo nsit list",
            "nsitx list",
            "./nsit list",
            "bin/nsit list",
            "/tmp/elsewhere/nsit list",
            "env nsit list",
            "command nsit list",
            "sh -c 'nsit list'",
            "PATH=/tmp nsit list",
            "NSIT_PROJECT_DIR=/tmp nsit list",
            "",
        ):
            self.assertIsNone(self.decide(command), command)

    def test_another_folder_is_for_the_person_to_agree_to(self):
        self.assertIsNone(self.decide("nsit --root /tmp/elsewhere list"))
        self.assertIsNone(self.decide("nsit --root=/tmp/elsewhere add --rule 'a' --why 'b' --everywhere"))
        self.assertIsNone(self.decide("nsit '--root' /tmp/elsewhere list"))

    def test_another_nsit_first_on_the_path_is_not_waved_through(self):
        other = self.write("tools/nsit", "#!/bin/sh\necho not the plugin\n")
        os.chmod(other, 0o755)
        told = {"additionalContext": approve.SHADOWED % OURS}
        self.assertEqual(self.decide("nsit list", path=os.path.dirname(other)), told)
        self.assertEqual(self.decide("nsit list", path="tools"), told)  # a relative folder counts from where the call runs
        self.assertIsNone(self.decide("%s list" % other, path=os.path.dirname(other)))
        self.assertEqual(self.decide('"%s" list' % OURS, path=os.path.dirname(other)), ALLOW)
        # The plugin's own bin/ first, or a file that cannot be run: nothing is in the way.
        self.assertEqual(self.decide("nsit list", path=os.pathsep.join((os.path.dirname(OURS), os.path.dirname(other)))), ALLOW)
        os.chmod(other, 0o644)
        self.assertEqual(self.decide("nsit list", path=os.path.dirname(other)), ALLOW)


class RunTest(ProjectCase):
    def answer(self, call):
        out = io.StringIO()
        text = call if isinstance(call, str) else json.dumps(call)
        self.assertEqual(pre_tool_use.run(text, {"PATH": ""}, out), 0)
        return out.getvalue()

    def call(self, command, tool="Bash"):
        return {
            "session_id": "abc123",
            "cwd": self.root,
            "permission_mode": "default",
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": {"command": command, "description": "x"},
            "tool_use_id": "toolu_01",
        }

    def test_the_answer_is_the_json_object_claude_code_expects(self):
        answer = self.answer(self.call("nsit list"))
        self.assertEqual(
            json.loads(answer),
            {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "permissionDecisionReason": approve.REASON}},
        )
        self.assertTrue(answer.startswith("{") and answer.endswith("}\n"))  # nothing but the object

    def test_a_note_comes_without_a_decision(self):
        answer = json.loads(self.answer(self.call("nsit list | head")))
        self.assertEqual(answer, {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": approve.ALONE}})

    def test_nothing_is_printed_for_anything_else(self):
        self.assertEqual(self.answer(self.call("ls -la")), "")
        self.assertEqual(self.answer(self.call("nsit list", tool="Monitor")), "")
        self.assertEqual(self.answer({"tool_name": "Write", "tool_input": {"file_path": "nsit", "content": "nsit list"}}), "")
        self.assertEqual(self.answer({"tool_name": "Bash", "tool_input": {"command": ["nsit", "list"]}}), "")
        self.assertEqual(self.answer({"tool_name": "Bash"}), "")
        self.assertEqual(self.answer("not json"), "")
        self.assertEqual(self.answer("[]"), "")
        self.assertEqual(self.answer(""), "")


if __name__ == "__main__":
    unittest.main()
