# Four things to put right before the commit

**Their words:**

(one message, sent as pasted text)

> Tests pass here too (523) and ./check has no FAIL. I played all 17 moments through again on both models with this code. The hidden failures work: on Haiku every failing call was piped, the lesson was recorded in that session for both commands, and the next session ran `make setup` first; on Sonnet the note about the commands in backticks came up and Sonnet added `make test` to the entry. Four small things to put right before the commit.
>
> 1. `--who` is now rewritten inside names and roles (git user Sam Tester):
> - `'I. Petrov'` becomes "Sam Tester. Petrov", `'J. I. Smith'` becomes "J. Sam Tester. Smith";
> - `'Dana, user researcher'` becomes "Dana, Sam Tester researcher", `'Marta, the user experience lead'` becomes "Marta, Sam Tester experience lead", `'User Support team'` becomes "Sam Tester Support team".
> Put the name in only for a whole part of the value that is nothing but a word for the person at the keyboard: "Marta, with the user", "Marta and me", "me and Oleg", "the user and Marta", "Marta & I". Everything else stays as given, also "Oleg, on behalf of the user" and "Anna (I agreed)". An initial is never such a word.
>
> 2. A `--who` that says nothing. Haiku passed `--who 'not stated'` for "Deploys moved to Thursdays, the ops team changed their on-call rota. Record it.", and the entry now says who: "not stated". Treat "not stated", "unknown", "unspecified", "n/a", "none" and the like as no `--who`: the default, with the note.
>
> 3. `nsit update` took a new decision for a rewording. The entry was "Keep lines to 100 characters in this project.", who Marta. For "We changed our mind: the line length is 120 now, the reviewers found 100 too tight." Haiku ran `nsit update <id> --rule 'Keep lines to 120 characters in this project.' --why 'Reviewers found 100 too tight; ...'`. The entry now says that Marta decided 120 on the day she decided 100, and the 100 is gone. `update` is for the same rule in better words, with another reason or another scope. When `--rule` says something else than the old rule, refuse before anything is written and print the `nsit supersede` line to run instead. You decide how to tell the two apart (a new `--why` next to a new `--rule`, a number that changed); a rewording such as "src/api/" becoming "src/http/" after a move must still go through. Give me the pairs you tried.
>
> 4. A green test run is taken for a hidden failure. The sign for an unknown or invalid command, option, flag or argument also fires on what a passing run prints about its tests, and the group is then "lesson", so Claude is told to record something next to a run that passed:
> - `npm test 2>&1 | tail -20`: " PASS  src/cli.test.js", "  ✓ rejects an invalid option (3 ms)", "  ✓ prints an error for an unknown command (1 ms)", "Tests:       2 passed, 2 total";
> - `make test 2>&1 | tail -20`: unittest's "An unknown option is rejected. ... ok", then "Ran 2 tests in 0.001s" and "OK";
> - `make check 2>&1 | tail`: "help: unknown commands are listed with --all", then "all checks passed".
> Let that sign count only where a failed program says it, not on a line that reports a passed test, and not when the output ends on a runner's line for a run that passed.
>
> Tests for all four, the work log. No headless runs needed. When done, stop and report. Don't commit yet.

**What I did:**

- They told me the tests pass for them (523), `./check` has no FAIL, and what their runs on both models showed. `git status` here showed main level with origin/main and the second part of the last round not committed.
- I did all of this myself; no helper agents and no headless runs.

1, who (`cli.py`):

- The value is cut at commas, semicolons, "and", "with", "plus", `&` and `+`. The name goes in only for a whole part that is nothing but "the user", "me", "myself", "I" and the like, after a leading "with" or "and".
- Their five values that were damaged now stay as given, and so do "Oleg, on behalf of the user" and "Anna (I agreed)". "I." is never such a word.

2, a who that says nothing (`cli.py`):

- "not stated", "unknown", "unspecified", "not specified", "n/a", "none", "nobody", "anonymous", "tbd" and the like give the default with a note, for add, update and supersede. For a lesson the default is "nobody".

3, update is not for another rule (`cli.py`):

- `nsit update --rule` is refused, with exit code 2 and nothing written, when the new rule says something else. The message names the reason, quotes the entry and prints the `nsit supersede` line with the rule, the reason and the other options that were given.
- How I tell them apart, in this order:
  - a number, a version, a weekday or a month that both wordings name and that differ;
  - the same words with a "not" added or taken away;
  - hardly a word in common;
  - a new `--why` together with a wording that is not close to the old one.
- A check that the new rule repeats another entry still comes first, as before.
- Pairs refused: 100 to 120 characters (with and without a new reason); "Two approvals" to "Three approvals"; "Deploy on Thursdays" to "on Tuesdays"; "the v1 endpoints" to "the v2 endpoints"; "Python 3.8" to "3.12"; "Use semicolons" to "Do not use semicolons"; "Squash commits before merging" to "Never squash ..."; "Use pnpm" to "Use yarn".
- Refused only with a new reason: "Use tabs for indentation" to "Use spaces for indentation"; "Leave src/billing alone" to "Do not touch src/billing". The second is a rewording, refused wrongly.
- Pairs that go through: "src/api/" to "src/http/" (with and without a new reason); a spelling put right; "Run tests with pnpm test" to "Run the tests with `pnpm test`, never `npm test`" with a new reason; "Keep lines to 100 characters in this project" to "Keep every line to at most 100 characters"; "No deploys on Fridays" to "... or the day before a holiday"; "Keep lines short" to "Keep lines to 100 characters"; "Never push to main" to "Do not push to main directly".
- A limit: "Use tabs for indentation" to "Use spaces for indentation" without a new reason goes through. No number, no "not", and most words are the same.

4, a green run is no hidden failure (`failures.py`):

- The sign for a wrong use now counts only in the form a failed program gives it: at the start of a line, after the program's name or "error:", followed by a colon, a quote, a dash or the end of the line; or "is not a ... command".
- It does not count on a line that reports a passed test (a tick, "PASS", "passed", "... ok"), and not when one of the last three lines is a runner's line for a run that passed ("OK", "Tests: 2 passed, 2 total", "4 passed in 0.02s", "all checks passed").
- Their three runs give nothing now. "error: unknown option '--fast'", "Unknown command: 'tset'", "git: 'psuh' is not a git command", "run.py: error: unrecognized arguments: -x" are still seen, and read as a lesson.
- The two helper sets of the last round give what they gave: 45 and 48 of 50 seen, no good call taken.

The skill has one sentence on 2 and one on 3. The README's test count is now "about 530".

Checks:

- Tests: 531 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: no FAIL, one WARN (a work log entry not committed).
- I committed nothing.

**Files changed:**

- `README.md`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/failures.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_cli.py`
- `solution/tests/test_failures.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes; the second part of the last round and this one are both in the working tree.
