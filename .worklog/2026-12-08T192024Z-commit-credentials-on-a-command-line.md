# Commit: credentials typed as command-line arguments are refused

**Their words:**

> Tests pass here too (552) and ./check has no FAIL. I tried both lists through `nsit add`, each line alone: all 22 with a typed credential are refused, and all 24 harmless ones are saved. I also tried 32 more harmless lines close to the new patterns against the last commit and this code: 31 are saved as before. One changed, a sentence that names curl and then `docker run -u 1000:1000` with no `;` or `|` between them, and I can live with that. In real headless sessions on Sonnet and Haiku, with a script that takes `--password <value>`, the entry was written with a placeholder and the password was nowhere in the memory. Commit this as one commit with a short plain message, the work log entries included. Don't push, I'll push after I look at the commit.

**What I did:**

- They told me the tests pass for them (552) and `./check` has no FAIL, and what they tried: both lists through `nsit add`, 32 more harmless lines against the last commit and this code (one of them is refused now, and they accept that), and headless sessions of their own on Sonnet and Haiku.
- `git status` showed main level with origin/main and the working tree as I left it after the last entry: four changed files and one work log entry not committed.
- Before committing I ran the tests (552 pass) and `./check`: no FAIL, one WARN (a work log entry not committed).
- I committed the change as one commit on main with a short message. I staged `README.md`, `solution/` and `.worklog/` by name. The commit holds the work log entry of the last reply and this one.
- I did not push. They said they will push after they look at the commit.

**Files changed:** none besides this entry. The commit holds the files of the change as they were, and the work log entries.

**Where it stands:** done. Committed on main, not pushed: waiting for them to look at the commit and push.
