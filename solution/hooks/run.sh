#!/bin/sh
# Starts one hook of this plugin:   run.sh <hook-name>     (the hook's JSON input is on stdin)
#
# The hooks are written in Python. This wrapper makes sure a session still works when Python
# 3.8 or newer is missing (python3, or else python): session-start then prints the stored
# entries with plain shell, and every other hook does nothing. A hook started here never fails
# the session.

here=$(cd "$(dirname "$0")" && pwd) || exit 0
root=$(dirname "$here")
hook=${1:-}

. "$root/lib/find-python.sh"
if nsit_find_python; then
  "$NSIT_PYTHON" -I -B "$root/lib/nsit_main.py" hook "$hook" && exit 0
  # The Python hook failed before printing anything: fall through to the plain-shell version.
fi

# Prints the folder that holds the entries, if there is one.
# Same rule as find_root() in lib/nsit/store.py: the folder Claude was started in, or a folder
# above it that already has a store, no higher than the top of the git repository.
find_entries() {
  base=${CLAUDE_PROJECT_DIR:-$PWD}
  top=$base
  while [ ! -e "$top/.git" ]; do
    parent=$(dirname "$top")
    if [ "$parent" = "$top" ]; then
      top=
      break
    fi
    top=$parent
  done
  dir=$base
  while :; do
    if [ -d "$dir/.never-say-it-twice/entries" ]; then
      printf '%s\n' "$dir/.never-say-it-twice/entries"
      return 0
    fi
    if [ -z "$top" ] || [ "$dir" = "$top" ]; then
      return 1
    fi
    dir=$(dirname "$dir")
  done
}

# The session-start index without Python: the header lines of every active entry, as stored.
session_start_plain() {
  echo "# Project memory (never-say-it-twice)"
  echo
  echo "Python 3.8 or newer was not found on this machine (looked for python3 and python), so the plugin's nsit command and its checks are off in this session."
  if entries=$(find_entries); then
    echo "These are the active entries, as stored in .never-say-it-twice/entries/ (one file each). Follow them; each says where it applies and until when."
    echo
    for file in "$entries"/*.md; do
      [ -f "$file" ] || continue
      name=${file##*/}
      awk -v name="${name%.md}" '
        NR == 1 { if ($0 != "---") exit; next }
        $0 == "---" { exit }
        $0 == "status: active" { active = 1 }
        /^(rule|why|who|when|applies|paths|commands|tasks|until): / { lines = lines "  " $0 "\n" }
        END { if (active) printf "- %s\n%s", name, lines }
      ' "$file"
    done
  else
    echo "Nothing is stored for this project yet."
  fi
  echo
  echo "To keep something the person decides, or to change or end an entry, follow \"By hand\" in the never-say-it-twice:remember skill."
}

case "$hook" in
  # Claude Code caps a hook's output at 10,000 characters.
  session-start) session_start_plain | head -c 9000 ;;
esac
exit 0
