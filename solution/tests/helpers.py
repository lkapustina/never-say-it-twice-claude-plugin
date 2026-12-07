"""Shared by the tests. Run them from the top of the repo:

    python3 -m unittest discover -s solution/tests
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SOLUTION = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(SOLUTION, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from nsit import cli  # noqa: E402
from nsit.store import Store  # noqa: E402

TODAY = "2026-12-06"
WHY = "The person said so in the first session."


def fake(*parts):
    """A made-up secret, put together at run time so that no test file holds one in one piece."""
    return "".join(parts)


class ProjectCase(unittest.TestCase):
    """A throwaway project folder, and `nsit` run inside it."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="nsit-test-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.env = {"USER": "tester"}
        self.store = Store(self.root)

    def nsit(self, *argv, **options):
        """Run the command. Returns (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
            code = cli.main(
                ["--root", self.root] + list(argv),
                env=options.get("env", self.env),
                out=out,
                err=err,
                today=options.get("today", TODAY),
            )
        return code, out.getvalue(), err.getvalue()

    def add(self, rule, *more):
        """Add an entry that must be accepted. Returns its id."""
        scope = [] if any(flag in more for flag in ("--path", "--command", "--task", "--everywhere")) else ["--everywhere"]
        argv = ["add", "--rule", rule] + ([] if "--why" in more else ["--why", WHY]) + scope + list(more)
        code, out, err = self.nsit(*argv)
        self.assertEqual(code, 0, err)
        return out.split()[1]

    def write(self, relative, text):
        path = os.path.join(self.root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def read(self, entry_id):
        with open(self.store.path(entry_id), encoding="utf-8") as handle:
            return handle.read()

    def files(self):
        try:
            return sorted(os.listdir(self.store.dir))
        except OSError:
            return []


class HookCase(ProjectCase):
    """A project plus what Claude Code gives a hook: its JSON input and a data folder for the plugin."""

    def setUp(self):
        ProjectCase.setUp(self)
        self.data = tempfile.mkdtemp(prefix="nsit-data-")
        self.addCleanup(shutil.rmtree, self.data, True)
        self.hook_env = {"CLAUDE_PROJECT_DIR": self.root, "CLAUDE_PLUGIN_DATA": self.data, "PATH": ""}
        self.session = "0a1b2c3d-session-1"
        self.same_turn = False
        self.turn_number = 1  # Claude Code gives every message of the person an id; all hooks of that turn carry it

    def call(self, event, **fields):
        given = {
            "session_id": self.session, "cwd": self.root, "permission_mode": "default", "hook_event_name": event,
            "prompt_id": "0000aaaa-prompt-%d" % self.turn_number,
        }
        given.update(fields)
        return json.dumps(given)

    def later(self):
        """Let time pass: what was given a moment ago has been read by now."""
        folder = os.path.join(self.data, "sessions")
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            if name.endswith(".last"):
                os.utime(os.path.join(folder, name), (1, 1))

    def _answer(self, run, stdin, event):
        """What the hook answered, without the event name. An empty dict when it printed nothing."""
        out = io.StringIO()
        self.assertEqual(run(stdin, self.hook_env, out), 0)
        if not self.same_turn:
            self.later()  # each call is its own turn, unless a test says otherwise
        if not out.getvalue():
            return {}
        answer = json.loads(out.getvalue())["hookSpecificOutput"]
        self.assertEqual(answer.pop("hookEventName"), event)
        return answer

    def before(self, tool, **tool_input):
        """Run the PreToolUse hook for one tool call."""
        from nsit import pre_tool_use

        extra = {"agent_id": tool_input.pop("agent_id")} if "agent_id" in tool_input else {}
        stdin = self.call("PreToolUse", tool_name=tool, tool_input=tool_input, tool_use_id=tool_input.pop("tool_use_id", "toolu_01"), **extra)
        return self._answer(pre_tool_use.run, stdin, "PreToolUse")

    def after(self, tool, **tool_input):
        """Run the PostToolUse hook for one tool call that has run. Returns the note for Claude, or ''."""
        from nsit import post_tool_use

        extra = {"agent_id": tool_input.pop("agent_id")} if "agent_id" in tool_input else {}
        stdin = self.call("PostToolUse", tool_name=tool, tool_input=tool_input, tool_response={}, tool_use_id=tool_input.pop("tool_use_id", "toolu_01"), **extra)
        return self._answer(post_tool_use.run, stdin, "PostToolUse").get("additionalContext", "")

    def says(self, prompt):
        """Run the UserPromptSubmit hook for one message. Returns the text added for Claude, or ''."""
        from nsit import user_prompt

        self.turn_number += 1
        return self._answer(user_prompt.run, self.call("UserPromptSubmit", prompt=prompt), "UserPromptSubmit").get("additionalContext", "")

    def failed(self, command, output="", code=1, **fields):
        """Run the PostToolUseFailure hook for a Bash command that ended with `code`. Returns the note for Claude, or ''."""
        from nsit import post_tool_use

        given = dict(tool_name="Bash", tool_input={"command": command}, tool_use_id="toolu_01", error="Exit code %d\n%s" % (code, output), is_interrupt=False)
        given.update(fields)
        return self._answer(post_tool_use.run_failure, self.call("PostToolUseFailure", **given), "PostToolUseFailure").get("additionalContext", "")

    def worked(self, command, output="", **fields):
        """Run the PostToolUse hook for a Bash command that ended with 0, with `output` as what it printed."""
        from nsit import post_tool_use

        response = {"stdout": output, "stderr": "", "interrupted": False, "isImage": False, "noOutputExpected": False}
        stdin = self.call("PostToolUse", tool_name="Bash", tool_input={"command": command}, tool_response=response, tool_use_id="toolu_01", **fields)
        return self._answer(post_tool_use.run, stdin, "PostToolUse")

    def stops(self, active=False):
        """Run the Stop hook. Returns what Claude is asked before the turn ends, or ''."""
        from nsit import stop

        stdin = self.call("Stop", stop_hook_active=active, last_assistant_message="Done.")
        return self._answer(stop.run, stdin, "Stop").get("additionalContext", "")

    def session_files(self):
        """Everything the hooks keep about sessions: file name -> text."""
        folder = os.path.join(self.data, "sessions")
        found = {}
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            with open(os.path.join(folder, name), encoding="utf-8") as handle:
                found[name] = handle.read()
        return found

    def starts(self, source="startup", today=None):
        """Run the SessionStart hook. Returns the index."""
        from nsit import session_start

        out = io.StringIO()
        self.assertEqual(session_start.run(self.call("SessionStart", source=source), self.hook_env, out, today), 0)
        return out.getvalue()

    def path(self, relative):
        return os.path.join(self.root, relative)

    def given_ids(self):
        """The ids noted as given, per session file."""
        folder = os.path.join(self.data, "sessions")
        found = {}
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if name.endswith(".ids"):
                with open(os.path.join(folder, name), encoding="utf-8") as handle:
                    found[name] = handle.read()
        return found


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class GitCase(HookCase):
    """A project that is a git repository with one commit on main, and hooks that can find git."""

    FILES = {"src/api/users.js": "users\n", "src/api/orders.js": "orders\n", "src/web/format.js": "format\n", "docs/guide.md": "guide\n"}

    def setUp(self):
        HookCase.setUp(self)
        self.git_env = {
            "PATH": os.environ["PATH"], "HOME": self.root, "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C",
            "GIT_AUTHOR_NAME": "Ada Example", "GIT_AUTHOR_EMAIL": "ada@example.com",
            "GIT_COMMITTER_NAME": "Ada Example", "GIT_COMMITTER_EMAIL": "ada@example.com",
        }
        self.env = dict(self.git_env, USER="tester")
        self.hook_env["PATH"] = os.environ["PATH"]
        self.hook_env["HOME"] = self.root
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        for relative, text in self.FILES.items():
            self.write(relative, text)
        self.commit("first")

    def git(self, *argv):
        done = subprocess.run(["git"] + list(argv), cwd=self.root, env=self.git_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual(done.returncode, 0, "git %s: %s" % (" ".join(argv), done.stderr))
        return done.stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def branch_with_work(self, name, relative="src/web/new.js"):
        """A branch with one commit of its own, left behind on main."""
        self.git("checkout", "-q", "-b", name)
        self.write(relative, "new\n")
        self.commit("work on " + name)
        self.git("checkout", "-q", "main")
