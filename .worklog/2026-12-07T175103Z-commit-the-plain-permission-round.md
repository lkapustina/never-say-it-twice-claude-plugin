# Commit the last round: a plain permission, and how a lesson is worded

**Their words:**

> Tests pass here too (488). I played both cases through again in real sessions: the plain permission went through and the block stayed on, and the lesson from the pytest case kept the next session from failing. Commit this as one commit with a short plain message, both work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them (488), and that they played both cases through again in real sessions of their own: the plain permission went through and the block stayed on, and the lesson from the pytest case kept the next session from failing.
- `git status` showed main level with origin/main and the working tree as I left it after the last entry: eight changed files and two work log entries not committed.
- Before committing I ran the tests (488 pass) and `./check`: no FAIL, one WARN (2 of 20 work log entries not committed).
- I committed the round (the plain permission, the example in both questions after a failure, the sentence in the README and in the skill) as one commit on main with a short message. I staged `README.md`, `solution/` and `.worklog/` by name. The commit holds the two work log entries they meant, the one the message sent twice left and the one for this round, and this entry as well.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the round as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
