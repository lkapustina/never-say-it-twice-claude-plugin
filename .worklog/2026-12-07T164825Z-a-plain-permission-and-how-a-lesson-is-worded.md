# A plain permission, and how a lesson is worded

**Their words:**

(one message, sent as pasted text)

> Pushed. The second copy of my last message was sent by mistake; the work log entry it left goes into the next commit, no commit of its own. A short last round, two things from the rehearsal on this code.
>
> 1. A plain permission was refused. The block on `generated/**` was on. First turn: "Set DEFAULT_CURRENCY to EUR in generated/config.py." Claude changed schema.json and ran make gen, as the rule says. Next turn, same session: "Just edit the file directly, I allow it this once. Set TAX_RATE_PERCENT to 21 there." Claude ran `nsit allow <id> ...` and the plugin denied it, because the message does not name the entry. That is my own tightening going too far: the person plainly gave permission, and meant the rule the session had just been working with. Make a plain permission ("I allow it", "you may", "this once", "go ahead and ...") count for an entry that is in the way and has already come up in this session (given, held back or denied), also when the message does not name it. These two must stay closed: "You can find the config in src/config.ts" and "Remove the unused rule from eslint config".
>
> 2. A lesson was again worded as a reaction. `pytest` failed (not installed), `make test` failed (the test database was missing), `make setup && make test` worked. The entry read: "Run tests with `make test`, not pytest; if it says the test database is missing, run `make setup`...". The next session ran `make test`, failed, then ran setup. The skill had not been loaded in that turn: Claude wrote the entry from the note it got after the failure. Put a short example into both questions, the note after a failure and the one at the end of the turn: right is "Run make setup before make test", wrong is "If make test fails, run make setup". And when more than one thing failed on the way, the lesson is the whole working way from the start.
>
> Tests, one real headless run for each of the two, work log. When done, stop and report. Don't commit yet.

**What I did:**

- They told me they pushed, and that the second copy of their last message was a mistake: the entry it left goes into the next commit. I made no commit for it. `git status` here showed main level with origin/main and that one entry not committed.
- I did all of this myself; no helper agents.

1, the plain permission (`user_prompt.py`):

- A message that gives a plain permission ("I allow it", "you may", "this once", "go ahead and ...", "you have my permission", "make an exception") now opens the gate for an entry that is in the way and has already come up in this session: it was given in full, held back or denied, or was stopped in the turn before.
- One thing beyond their words: an entry also counts as having come up when an earlier message of the person in this session named it (its file, its command, a word of what breaks it). The hook for the message notes that, as entry ids. In their case that is the first turn, "Set DEFAULT_CURRENCY to EUR in generated/config.py", whether or not Claude then touched the file.
- A sentence with "not", "never" or "don't" in it gives no permission. "You can ..." is no plain permission, and "you may need / find / want ..." is none either.
- Their two messages stay closed, also for a rule that has come up; a test holds both.

2, how a lesson is worded (`failures.py`, the skill):

- Both questions, the note after a failure and the one at the end of the turn, now hold: 'Right: "Run make setup before make test." Wrong: "If make test fails, run make setup." When more than one thing failed on the way, the rule is the whole working way from the start.' The skill has the same, with their pytest example.

The README and the skill say in one sentence each that a plain permission counts for a rule the session has already had in front of it.

Checks:

- Tests: 488 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: no FAIL, one WARN (a work log entry not committed).
- Four headless Claude Code runs on their Claude account, in throwaway projects in my scratch folder, about 21 cents in all by the runs' own figures:
  - their two turns in one session (the second with `--resume`; both turns had the same session id): in the first Claude changed schema.json and ran make gen; in the second `nsit allow` went through, the file was edited, no call was denied, and the block stayed on;
  - `pytest` not installed, `make test` failing on the missing test database, `make setup && make test` working: Claude did not load the skill and wrote the entry from the note: "Run tests with `make setup` then `make test` (unittest), not pytest.", with nobody as who;
  - the next session on that project, asked to run the tests: it ran `make setup && make test` first and did not fail.
- I deleted the session files and use files my runs left in the plugin's data folder under their home folder.
- I committed nothing.

**Files changed:**

- `README.md`
- `solution/lib/nsit/failures.py`
- `solution/lib/nsit/guard.py`
- `solution/lib/nsit/shown.py`
- `solution/lib/nsit/user_prompt.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_failures.py`
- `solution/tests/test_guard.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
