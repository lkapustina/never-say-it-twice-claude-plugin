"""Starts the plugin's Python code.

    nsit_main.py cli <arguments>    the write command (bin/nsit)
    nsit_main.py hook <name>        a hook (hooks/run.sh)

Both wrappers first make sure python3 is 3.8 or newer, and run this file with `python3 -I -B`,
so nothing from the project's folder or the user's environment is imported.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main(argv):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    kind, rest = (argv[0] if argv else ""), argv[1:]
    if kind == "cli":
        from nsit import cli

        return cli.main(rest)
    if kind == "hook":
        from nsit import hooks

        return hooks.main(rest)
    sys.stderr.write("usage: nsit_main.py cli <arguments> | hook <name>\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
