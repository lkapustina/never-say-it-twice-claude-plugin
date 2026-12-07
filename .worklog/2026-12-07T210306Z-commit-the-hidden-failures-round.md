# Commit the round: hidden failures, and the four things put right

**Their words:**

> Tests pass here too (531) and ./check has no FAIL. I tried all four by hand: names and roles in `--who` stay as given, "not stated" gives the default, the update from 100 to 120 is refused and the supersede line it prints runs as it is, and the green runs give no note. On Haiku the moments these touch came out right in real sessions. Commit this as one commit with a short plain message, both work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them (531) and `./check` has no FAIL, that they tried all four fixes by hand, and that the moments these touch came out right in their own Haiku sessions.
- `git status` showed main level with origin/main and the working tree as I left it after the last entry: eleven changed files and two work log entries not committed.
- Before committing I ran the tests (531 pass) and `./check`: no FAIL, one WARN (work log entries not committed).
- I committed both rounds that were in the working tree as one commit on main with a short message: the failure that a pipe hides, a lesson that names every command that failed, "again" with a file name, the fixes to `--who`, and `nsit update` refusing a rule that says something else. I staged `README.md`, `solution/` and `.worklog/` by name. The commit holds the two work log entries they meant and this entry as well.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the two rounds as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
