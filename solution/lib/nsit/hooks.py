"""Runs one hook by name. hooks/run.sh calls this with the hook's JSON input on stdin."""
import os
import sys
from typing import Sequence


def _stdin() -> str:
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    return sys.stdin.buffer.read().decode("utf-8", "replace")


def main(argv: Sequence[str]) -> int:
    name = argv[0] if argv else ""
    if name == "session-start":
        from . import session_start

        return session_start.run(_stdin(), os.environ, sys.stdout)
    if name == "pre-tool-use":
        from . import pre_tool_use

        return pre_tool_use.run(_stdin(), os.environ, sys.stdout)
    if name == "user-prompt-submit":
        from . import user_prompt

        return user_prompt.run(_stdin(), os.environ, sys.stdout)
    if name == "post-tool-use-failure":
        from . import post_tool_use

        return post_tool_use.run_failure(_stdin(), os.environ, sys.stdout)
    if name == "post-tool-use":
        from . import post_tool_use

        return post_tool_use.run(_stdin(), os.environ, sys.stdout)
    if name == "stop":
        from . import stop

        return stop.run(_stdin(), os.environ, sys.stdout)
    return 0  # a hook this version does not know: do nothing, let the session go on
