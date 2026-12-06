# Commit the two fixes

**Their words:**

> Tests pass here too, and the three cases are refused now. Keep the closing 2>&1 allowance. Commit this as one commit with a short plain message, all work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them and that the three cases are refused now.
- They told me to keep the closing `2>&1` allowance. It is already in the hook, so I changed nothing for that.
- Before committing I ran the tests (150 pass) and `./check`: one FAIL (README is still the challenge brief) and one WARN (work log entries not committed).
- I committed the two fixes (the stricter secret check, the hook that approves one nsit command) and all work log entries, this one included, as one commit on main with a short message.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the two fixes as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
