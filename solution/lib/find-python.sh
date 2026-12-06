# Sourced by bin/nsit and hooks/run.sh.
#
# nsit_find_python: finds a python3 that is 3.8 or newer. Sets NSIT_PYTHON and returns 0,
# or returns 1 when there is none. The plugin needs nothing beyond Python's standard library.

nsit_find_python() {
  NSIT_PYTHON=$(command -v python3 2>/dev/null) || return 1
  [ -n "$NSIT_PYTHON" ] || return 1
  # On macOS /usr/bin/python3 is a stub: without the developer tools it opens an install
  # dialog instead of running. Ask xcode-select first, so no dialog pops up.
  if [ "$NSIT_PYTHON" = /usr/bin/python3 ] && [ "$(uname -s 2>/dev/null)" = Darwin ]; then
    xcode-select -p >/dev/null 2>&1 || return 1
  fi
  "$NSIT_PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1
}
