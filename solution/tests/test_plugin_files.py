"""Checks on the plugin's own files: they must run on Python 3.8 and be wired up as documented."""
import ast
import json
import os
import re
import unittest

from helpers import LIB, SOLUTION

BUILTIN_GENERICS = ("list", "dict", "set", "tuple", "frozenset", "type")
NEWER_METHODS = ("removeprefix", "removesuffix")  # Python 3.9


def python_files():
    for folder, _folders, files in os.walk(LIB):
        for name in files:
            if name.endswith(".py"):
                yield os.path.join(folder, name)


class Python38Test(unittest.TestCase):
    def test_the_code_parses_as_python_3_8(self):
        for path in python_files():
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            tree = ast.parse(source, filename=path, feature_version=(3, 8))
            for node in ast.walk(tree):
                where = "%s:%s" % (os.path.relpath(path, SOLUTION), getattr(node, "lineno", "?"))
                if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                    self.assertNotIn(node.value.id, BUILTIN_GENERICS, where + ": use typing.List and friends")
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, NEWER_METHODS, where)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    notes = [arg.annotation for arg in node.args.args + node.args.kwonlyargs] + [node.returns]
                    for note in notes:
                        self.assertFalse(isinstance(note, ast.BinOp), where + ": use typing.Optional, not X | None")

    def test_only_the_standard_library_is_imported(self):
        allowed = {
            "argparse", "datetime", "fnmatch", "hashlib", "json", "math", "os", "re", "shlex", "stat", "subprocess", "sys", "tempfile", "time",
            "typing", "unicodedata", "nsit",
        }
        for path in python_files():
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [] if node.level else [(node.module or "").split(".")[0]]
                else:
                    continue
                for name in names:
                    self.assertIn(name, allowed, "%s imports %s" % (os.path.relpath(path, SOLUTION), name))


class WiringTest(unittest.TestCase):
    def read(self, *parts):
        with open(os.path.join(SOLUTION, *parts), encoding="utf-8") as handle:
            return handle.read()

    def test_the_session_start_hook_goes_through_the_wrapper(self):
        hooks = json.loads(self.read("hooks", "hooks.json"))
        (group,) = hooks["hooks"]["SessionStart"]
        (handler,) = group["hooks"]
        self.assertEqual(handler["type"], "command")  # SessionStart supports command hooks only
        self.assertEqual(handler["command"], 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" session-start')
        self.assertNotIn("matcher", group)  # every start: new, resumed, cleared, compacted

    def test_one_hook_runs_before_bash_file_and_search_calls(self):
        from nsit import recall

        hooks = json.loads(self.read("hooks", "hooks.json"))
        (group,) = hooks["hooks"]["PreToolUse"]
        # Only letters and "|": a list of exact tool names, not a pattern.
        self.assertRegex(group["matcher"], r"^[A-Za-z]+(\|[A-Za-z]+)*$")
        tools = group["matcher"].split("|")
        self.assertEqual(tools[0], "Bash")
        self.assertEqual(sorted(tools[1:]), sorted(recall.FILE_TOOLS))
        (handler,) = group["hooks"]
        self.assertEqual(handler["type"], "command")  # no model call decides this
        self.assertEqual(handler["command"], 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" pre-tool-use')

    def test_one_hook_runs_on_every_message(self):
        hooks = json.loads(self.read("hooks", "hooks.json"))
        (group,) = hooks["hooks"]["UserPromptSubmit"]
        self.assertNotIn("matcher", group)  # this event takes none
        (handler,) = group["hooks"]
        self.assertEqual(handler["type"], "command")  # plain pattern matching, no model call
        self.assertEqual(handler["command"], 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" user-prompt-submit')
        self.assertEqual(sorted(hooks["hooks"]), ["PostToolUse", "PostToolUseFailure", "PreToolUse", "SessionStart", "Stop", "UserPromptSubmit"])

    def test_hooks_run_after_a_bash_command_and_before_a_turn_ends(self):
        hooks = json.loads(self.read("hooks", "hooks.json"))
        from nsit import guard

        for event, name, tools in (
            ("PostToolUseFailure", "post-tool-use-failure", ("Bash",)),  # what a failed command may teach
            ("PostToolUse", "post-tool-use", ("Bash",) + guard.CHANGE_TOOLS),  # and whether a call that breaks a rule has run
        ):
            (group,) = hooks["hooks"][event]
            self.assertEqual(group["matcher"], "|".join(tools))
            (handler,) = group["hooks"]
            self.assertEqual(handler["command"], 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" ' + name)
        (group,) = hooks["hooks"]["Stop"]
        self.assertNotIn("matcher", group)
        (handler,) = group["hooks"]
        self.assertEqual(handler["command"], 'sh "${CLAUDE_PLUGIN_ROOT}/hooks/run.sh" stop')

    def test_the_guard_covers_every_tool_that_changes_a_file(self):
        from nsit import guard

        hooks = json.loads(self.read("hooks", "hooks.json"))
        tools = hooks["hooks"]["PreToolUse"][0]["matcher"].split("|")
        for tool in ("Bash",) + guard.CHANGE_TOOLS:
            self.assertIn(tool, tools)

    def test_the_plugin_says_what_it_does_where_people_install_it(self):
        plugin = json.loads(self.read(".claude-plugin", "plugin.json"))
        with open(os.path.join(os.path.dirname(SOLUTION), ".claude-plugin", "marketplace.json"), encoding="utf-8") as handle:
            market = json.load(handle)
        for description in (plugin["description"], market["plugins"][0]["description"]):
            self.assertNotIn("My entry", description)
            self.assertIn("memory of the project", description)
            self.assertLess(len(description), 400)
        self.assertEqual(market["plugins"][0]["name"], plugin["name"])
        with open(os.path.join(os.path.dirname(SOLUTION), ".gitignore"), encoding="utf-8") as handle:
            self.assertIn(".idea/", handle.read().split())

    def test_no_hook_makes_a_model_or_network_call(self):
        hooks = json.loads(self.read("hooks", "hooks.json"))
        for groups in hooks["hooks"].values():
            for group in groups:
                for handler in group["hooks"]:
                    self.assertEqual(handler["type"], "command")
        for path in python_files():
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            for name in ("urllib", "http.client", "socket", "requests", "anthropic"):
                self.assertNotIn("import " + name, source, path)

    def test_git_is_only_asked_about_the_repository_on_this_machine(self):
        from nsit import gitlocal

        self.assertFalse(gitlocal.LOCAL & {"fetch", "pull", "push", "clone", "ls-remote", "remote", "submodule", "archive", "bundle"})
        for path in python_files():
            if path.endswith("gitlocal.py"):
                continue
            with open(path, encoding="utf-8") as handle:
                source = handle.read()
            if os.path.basename(path) == "cli.py":  # asks for the git user name, nothing else
                self.assertEqual(source.count('"git"'), 1, path)
                self.assertIn('["git", "config", "user.name"]', source)
            else:  # the others may read the word git in a command line Claude wants to run, and start no program at all
                self.assertNotIn("subprocess", source, path)
                self.assertNotIn("os.system", source, path)
                self.assertNotIn("popen", source.lower(), path)

    def test_the_hook_finds_the_command_it_approves(self):
        from nsit import approve

        self.assertTrue(os.path.samefile(approve.OUR_NSIT, os.path.join(SOLUTION, "bin", "nsit")))

    def test_the_skill_has_a_name_and_says_when_to_use_it(self):
        text = self.read("skills", "remember", "SKILL.md")
        self.assertTrue(text.startswith("---\nname: remember\ndescription: "))
        header = text.split("---\n")[1]
        description = re.search(r"^description: (.+)$", header, re.M).group(1)
        self.assertLessEqual(len(description), 1536)  # more is cut off in Claude's skill list
        self.assertLessEqual(text.count("\n"), 500)

    def test_the_skill_and_the_index_name_the_same_things(self):
        from nsit import session_start
        from nsit.store import ENTRIES_DIR, STORE_DIR

        manifest = json.loads(self.read(".claude-plugin", "plugin.json"))
        self.assertEqual(session_start.SKILL, manifest["name"] + ":remember")
        skill = self.read("skills", "remember", "SKILL.md")
        self.assertIn(STORE_DIR + "/" + ENTRIES_DIR + "/", skill)
        self.assertIn(session_start.SKILL, self.read("hooks", "run.sh"))
        self.assertIn(session_start.SKILL, self.read("bin", "nsit"))

    def test_the_by_hand_template_in_the_skill_is_a_valid_entry(self):
        from nsit.store import parse_entry, validate

        skill = self.read("skills", "remember", "SKILL.md")
        template = re.search(r"```markdown\n(---\n.*?\n---\n)```", skill, re.S).group(1)
        entry, problems = parse_entry(template)
        self.assertEqual(problems, [])
        self.assertEqual(validate(entry), [])
        self.assertEqual(entry.status, "active")


if __name__ == "__main__":
    unittest.main()
