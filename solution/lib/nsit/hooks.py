"""Runs one hook by name. hooks/run.sh calls this with the hook's JSON input on stdin."""
import os
import sys
from typing import Sequence


def main(argv: Sequence[str]) -> int:
    name = argv[0] if argv else ""
    if name == "session-start":
        from . import session_start

        text = ""
        if sys.stdin is not None and not sys.stdin.isatty():
            text = sys.stdin.buffer.read().decode("utf-8", "replace")
        return session_start.run(text, os.environ, sys.stdout)
    return 0  # a hook this version does not know: do nothing, let the session go on
