# Commit the slice: lessons from failed commands, blocks, corrections in the reminder

**Their words:**

> Tests pass here too. I played the blocks and the failure lessons through in a scratch project: the reminder, the breach, the block, lifting it, and the question at the end of a turn all behave as you describe. Commit this as one commit with a short plain message, work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them, and that in a scratch project of theirs the reminder, the breach, the block, lifting it, and the question at the end of a turn behave as I described.
- `git status` showed main level with origin/main, and the working tree as I left it after the last entry.
- Before committing I ran the tests (405 pass) and `./check`: one FAIL (README is still the challenge brief) and one WARN (one work log entry not committed).
- I committed the slice (corrections in the reminder line, lessons from failed commands with the question at the end of a turn, breaking actions and blocks, lifting a block only when the person asks) and the two work log entries, this one included, as one commit on main with a short message.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the slice as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
