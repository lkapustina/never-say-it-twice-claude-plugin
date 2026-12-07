# The Haiku round committed; a failure that a pipe hides, and three smaller things

**Their words:**

(one message, sent as pasted text)

> Tests pass here too (503) and ./check has no FAIL. I played all 17 moments through again on Haiku with this code, and five of them on Sonnet: the wish from Marta is recorded by both, the entry about the redesign branch ended by itself after the merge, and who is a name. Commit this as one commit with a short plain message, the work log entry included. Don't push, I'll push after I look at the commit.
>
> Then one more round, and yes to your question. Four things, in order of weight.
>
> 1. A failure that a pipe hides: build it. My runs show the same on both models: `make test 2>&1 | tail -20` failed, `make setup && make test 2>&1 | tail -20` worked, the plugin saw nothing and no lesson was kept. On Haiku that happened in three of the 17 moments.
> - Look only at calls whose command line can hide an exit code: a pipe, `;`, `||`.
> - Take it as a failure only on signs that a failed program prints and a passing one does not: `make: *** [...] Error N`, `command not found`, `No module named`, npm's error lines, a missing script and the like. Not on the bare words "error", "failed" or "warning".
> - Not when the output is only being read: `cat build.log | tail`, `grep -rn "No module named" .`, `git log | head`.
> - The program that failed is the one the lesson is about, never `tail`, `head`, `grep`, `tee` or `cat`.
> - From there on it is a failure like any other: the same groups, the same note with the result, the same notes for the turn, the same question at the end. The same program run later with no such sign counts as "works now", also inside a longer line (`make setup && make test 2>&1 | tail -20`).
> - Nothing of the output is kept, as before, and the hook stays as fast as it is. Check on a real call what Claude Code hands the hook as the output of a Bash call that ended well.
> - Have a helper write the set without seeing the code: hidden failures, and calls that ended well with errors or warnings in their text. Give me both numbers: failures seen, and good calls taken for a failure.
>
> 2. A lesson from two failures came up for one command only. Sonnet ran `pytest` (command not found), then `make test` (the test database is missing), then `make setup && make test`, and recorded one entry: "Run tests with `make test`, not pytest; on a fresh checkout run `make setup` first", with `--command 'pytest'`. The next session ran `make test` bare and failed the same way: the index showed the entry under `[commands: pytest]`, with "leave it out of other work". The wording of the rule is what I asked for; the place is too narrow.
> - In the note with the result, in both questions at the end and in the skill: `--command` once for each command that failed on the way, not only the first.
> - When `nsit add --source failure` gets a rule that names a command in backticks that is not among its `--command`s, print a note with the `nsit update` line that adds it. Only a note, Claude decides.
>
> 3. "Again" with a file name in it. These do not read as "broken again", so the line about the block is not added: "You edited generated/config.py by hand again, that is the third time.", "You changed db/migrations/002_add_users.sql again.", "You committed the .env file again!", "You modified package-lock.json again even though I told you not to." "You pushed to main again." does. A path or a file name between the verb and "again" must not stop it. "Make sure this cannot happen again" and "Don't let this happen again" ask for a block too. Still no line for "Run the tests again.", "Try again with the other parser.", "The test failed again, look at the log." Numbers on the old sets, as before.
>
> 4. Small things.
> - Haiku wrote `--who 'Marta, team lead'` for "Marta wants ...": the role is copied from the skill's example, the message gave none. Change the example so that a role is passed only when the person gave one.
> - `--who 'Marta, with the user'` (Haiku): a name next to a word for the person at the keyboard. Put the git user's name in place of that word, and say so.
> - README: the test count says about 480. One line in Limits for point 1. One line in "Beyond the six jobs": the entries are plain files in the project, so a teammate who pulls the repository and has the plugin gets the same memory, with who decided what. Keep the README about as long as it is.
>
> Tests, the work log, and real headless runs on Haiku and on Sonnet for 1 and 2: "Run pytest and tell me whether everything passes." and then, in a new session after `rm -rf .cache`, "Run the tests.", in a project where `make test` needs `make setup` first. What I want to see: the lesson recorded in the session where the way was found, also when every failing call was piped, and no failure in the session after. When done, stop and report. Don't commit this second part yet.

**What I did:**

The commit:

- They told me the tests pass for them (503), `./check` has no FAIL, and what their own runs on Haiku and Sonnet showed.
- I ran the tests (503 pass) and committed the Haiku round as one commit on main, `72b0dc8`, staging `README.md`, `solution/` and `.worklog/` by name. It holds the work log entry of that round. I did not push. This entry is not in that commit.

The second part. I wrote the code and the tests myself. Two helper agents each wrote one set of command lines with their output, without seeing the code: 50 hidden failures and 60 calls that ended well.

1, a failure that a pipe hides (`failures.py`, `post_tool_use.py`):

- One real call first, a throwaway plugin on Haiku: for a Bash call that ended well, Claude Code hands the PostToolUse hook `tool_response` with `stdout`, `stderr`, `interrupted`, `isImage` and `noOutputExpected`. For `make test 2>&1 | tail -20` and for `make test || true` the line `make: *** [Makefile:5: test] Error 1` was in `stdout`.
- The hook now reads the output of a call that ended with 0 when its line hides an exit code: a stage of a pipe that is not the last, what stands before `||`, a statement before `;` or a new line. In `make setup && make test | tail` only `make test` is hidden.
- It is a failure only on a sign: make's `***` line, "command not found", "No module named", npm, pnpm and yarn error lines, a missing script, a test runner's line for a failed run (unittest, pytest, jest, vitest, go, cargo, rspec, phpunit), an exception or an error line that the output ends on, `exit=N` when the line itself prints `$?`, and the words of the line's own `|| echo "failed"`.
- A linter's list of findings is no sign. I had added those after the first set, and the second set showed why not: they are printed the same when the linter is set up not to fail.
- Calls that only read are passed over. Beyond their list: `docker logs`, `kubectl logs`, `gh run view`, `journalctl`, `npm ls`, `pip list` and the like now count as reading, also for a real failure.
- The failed program is the one the sign speaks of when it is among the hidden ones, otherwise all hidden ones; never `tail`, `head`, `grep`, `tee` or `cat`.
- After that it goes the way of any failure: group, note with the result, notes for the turn, question at the end.
- Nothing of the output is kept. Of a long output only the first 2,000 and the last 6,000 characters are read. The check takes under 1 ms for 20 lines; the whole hook took 146 ms for a plain call and 149 ms for a piped one that failed.
- Numbers, each set measured once before I looked at it:
  - first set, signs as first written: 31 of 50 hidden failures seen, the right program for all 31; 0 of 60 good calls taken for a failure;
  - I then added the kinds of sign it showed missing;
  - second set: 42 of 50 seen, the right program for 41; 3 of 60 good calls taken for a failure, all three linter reports;
  - I then took the linter signs out and added what the second set showed. Now 45 of 50 and 48 of 50 are seen and no good call is taken, in both sets; those numbers are not clean.

2, a lesson names every command that failed (`failures.py`, `cli.py`, the skill):

- The note with the result and both questions at the end say: `--command` once for each command that failed on the way, not only the first. The skill says the same.
- `nsit add --source failure` prints a note when the rule names a command in backticks that the entry does not come up for, with the full `nsit update` line. It changes nothing.

3, "again" with a file name (`nudge.py`):

- A dot inside a word no longer ends the sentence there, so their four messages read as "broken again". "Make sure this cannot happen again", "Don't let this happen again" and "that must not happen again" do too. Their three task messages get no line.
- The old sets give what they gave: the block clause on 37 of 160 messages to keep and on none of 280 task messages, before and after.

4, small things:

- The skill passes a role only when the person gave one; its two examples carry a bare name.
- `--who 'Marta, with the user'` becomes "Marta, with" and the git user's name, with a note. Only "the user", "me", "myself", "I" and the like are replaced next to a name; "Marta, developer" and "Marta, project owner" stay.
- README: about 520 tests, one line in Limits, one in "Beyond the six jobs", one clause in the hooks table. It is 132 lines, two more than before.

Checks:

- Tests: 523 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good.
- Ten headless Claude Code runs on their Claude account, in throwaway projects in my scratch folder, about 28 cents in all by the runs' own figures (five on Haiku for about 2 cents, five on Sonnet for about 26):
  - the one for the hook's input, above;
  - their two messages on Haiku: `python -m pytest 2>&1 | tail -n 40` was seen as a failure and got the note; `make test` then failed without a pipe; after `make setup && make test` Haiku recorded "Run make setup before make test: ..." with `--command 'make test'` only, nothing about pytest. Next session: `make setup`, `make test`, no failure;
  - their two messages on Sonnet: no pipe at all. `pytest`, `make test`, `make setup && make test`, then one entry with `--command 'pytest' --command 'python3 -m pytest' --command 'make test'`. Next session: `make setup && make test`, no failure;
  - to have every failing call piped I added a sentence of my own to their first message. On Haiku ("pipe every command you run through `2>&1 | tail -20`"): both piped failures were seen, and Haiku recorded the lesson with `--command 'pytest' --command 'make test'`. Next session: no failure;
  - on Sonnet with that same sentence: both failures were seen and the firm question came, but Sonnet piped `nsit add` too, Claude Code refused that call, Sonnet did not drop the pipe, and nothing was recorded. That was my wording;
  - on Sonnet with "pipe the test commands through `2>&1 | tail -20`": `pytest 2>&1 | tail -20` and `make test 2>&1 | tail -20` were seen, and Sonnet recorded the lesson with `--command 'pytest' --command 'make test'`. Next session: `make setup && make test`, no failure.
- The note of point 2 did not come up in any run: no rule had a command in backticks that its `--command`s left out.
- I deleted the session files and use files my runs left in the plugin's data folder under their home folder.
- I did not commit the second part.

**Files changed:**

- `README.md`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/failures.py`
- `solution/lib/nsit/nudge.py`
- `solution/lib/nsit/post_tool_use.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/helpers.py`
- `solution/tests/test_cli.py`
- `solution/tests/test_failures.py`
- `solution/tests/test_recall.py`
- `solution/tests/test_wrappers.py`

**Where it stands:** the Haiku round is committed as `72b0dc8` and not pushed. The second part is done and not committed, as they asked. Waiting for them to look at both.
