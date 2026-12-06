import io
import json
import os
import unittest

from helpers import ProjectCase, fake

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
        shown = text.count("\n- ")
        self.assertGreater(shown, 20)
        self.assertIn("%d more not shown here: run `nsit list`." % (120 - shown), text)
        self.assertIn("## Keeping the memory", text)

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


if __name__ == "__main__":
    unittest.main()
