"""Shared by the tests. Run them from the top of the repo:

    python3 -m unittest discover -s solution/tests
"""
import contextlib
import io
import os
import shutil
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
