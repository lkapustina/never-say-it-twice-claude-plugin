# Commit the slice: clean instructions, three block fixes, the README

**Their words:**

> Tests pass here too, and ./check is clean. I tried the three leftovers and played the instruction clean-up through in real headless sessions: the outdated line was replaced, a rule said twice was kept once, a changed decision replaced the old entry. Commit this as one commit with a short plain message, work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them and `./check` is clean, that they tried the three leftovers, and that in real headless sessions of theirs the outdated line was replaced, a rule said twice was kept once, and a changed decision replaced the old entry.
- `git status` showed main level with origin/main and the working tree as I left it after the last entry, plus one folder I did not make: `.idea/`, untracked. I left it alone and did not put it in the commit.
- Before committing I ran the tests (448 pass) and `./check`: no FAIL, one WARN (one work log entry not committed).
- I committed the slice (the three block leftovers, the instruction files read next to the memory, `nsit tidy`, the smaller index, the README) and the two work log entries, this one included, as one commit on main with a short message. I staged `README.md`, `solution/` and `.worklog/` by name.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the slice as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
