# Sourced by bin/nsit and hooks/run.sh.
#
# nsit_find_python: finds a Python that is 3.8 or newer: `python3`, or else `python` when that
# is one. Sets NSIT_PYTHON and returns 0, or returns 1 when there is none. The plugin needs
# nothing beyond Python's standard library.

nsit_python_fits() {
  "$1" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 8) else 1)' >/dev/null 2>&1
}

nsit_find_python() {
  for nsit_name in python3 python; do
    NSIT_PYTHON=$(command -v "$nsit_name" 2>/dev/null) || continue
    [ -n "$NSIT_PYTHON" ] || continue
    # On macOS /usr/bin/python3 is a stub: without the developer tools it opens an install
    # dialog instead of running. Ask xcode-select first, so no dialog pops up.
    if [ "$NSIT_PYTHON" = /usr/bin/python3 ] && [ "$(uname -s 2>/dev/null)" = Darwin ]; then
      xcode-select -p >/dev/null 2>&1 || continue
    fi
    nsit_python_fits "$NSIT_PYTHON" && return 0
  done
  NSIT_PYTHON=
  return 1
}
