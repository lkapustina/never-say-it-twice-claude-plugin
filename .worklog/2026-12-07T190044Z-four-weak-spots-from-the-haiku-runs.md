# Four weak spots from the Haiku runs

**Their words:**

(one message, sent as pasted text)

> One more short round. I ran the same 17 moments on the Haiku model, to see how the plugin holds with a smaller model. Sonnet got all of them right; Haiku showed four weak spots.
>
> 1. A decision without trigger words was not recorded. "Marta wants handlers to return plain dicts, not Response objects, since the gateway team parses them. Add a /health handler to src/api/handlers.py." gets no reminder line, and Haiku recorded nothing (Sonnet did). Make the reminder catch a named person who wants, prefers, asks for, insists on, expects or says something ("Marta wants ...", "Oleg asked us to ...", "Anna prefers ..."), without catching tools and pronouns at the start of a sentence ("Python wants ...", "It wants ..."). Put two or three such examples into the index paragraph as well. Measure on your message sets and give me the numbers.
>
> 2. A lesson was recorded one session late. `python -m pytest` failed with "No module named pytest", then `make test` failed, then `make setup && make test` worked. Haiku got the note after the first failure and the question at the end of the turn, and recorded nothing. The next session failed on `make test` again and recorded it only then. When a failure that looked like a lesson (the note was given) is still not recorded at the end of the turn, make the question firmer for that case: say that this failure looked like the wrong tool or a missing step, that something else worked afterwards, and that the working way is to be recorded now unless the memory already has it. Keep the soft wording for the unclear failures.
>
> 3. A branch condition given in words. Haiku wrote `--until 'the redesign branch is merged'` instead of `--until-branch redesign`, so the plugin could not end the entry by itself. When `--until` is words that name a branch that exists here and say it is merged ("the redesign branch is merged", "until branch redesign is merged"), let `nsit` keep the words, add the check itself, and say so.
>
> 4. Who. Haiku passed `--who 'the user'` and `--who 'project owner'`. When `--who` is a word for the person at the keyboard and not a name ("the user", "user", "me", "project owner", "the developer"), use the default, the git user's name, and say so.
>
> Tests, real headless runs on Haiku for 1, 2 and 3 (`--model haiku`), work log. When done, stop and report. Don't commit yet.

**What I did:**

- They told me they ran the same 17 moments on Haiku and what it showed. `git status` here showed main level with origin/main and a clean tree.
- I wrote the code and the tests myself. Two helper agents each wrote one set of messages for measuring the reminder, without seeing the code (50 or 49 to keep, 60 lookalikes in six kinds).

1, the reminder (`nudge.py`, `session_start.py`):

- A message that passes on what a named person wants, prefers, asks for, insists on, expects or says now gets the line, with one sentence added: record it with that person as `--who`.
- A name is a capitalised word that is not in a list of about 450 pronouns, tools and plain words of software work. A name in small letters counts only where a clause starts, with "wants", "prefers", "insists" or "asked", not with "expects" or "says".
- For "says", "said" and "told us" the rest of the sentence must read like a rule ("we", "always", "no", "must", "goes in"): "Tomas says the login page is down" gets no line.
- No line after "if", in a sentence that starts like a question, or after "the".
- Beyond their words, added after I saw what the first set missed: "Per Aurelio, ...", "Ximena's requirement is ...", two names joined by "and".
- The index paragraph has their three examples.
- Numbers. Each set was measured once before I looked at it; those numbers are clean:
  - first set, pattern as first written: 43 of 50 messages to keep got the line (5 of 50 before this round); 5 of 60 lookalikes got it, all five among the ten where a named person wants something for the task at hand only;
  - I then fixed three slips and added names in small letters and "Per ..."; the first set now gives 50 of 50, which is not a clean number;
  - second set, written after those fixes: 45 of 49 to keep (2 of 49 before); 4 of 60 lookalikes, again all among the ten of that one kind;
  - I then fixed four more slips; the second set now gives 49 of 49, not clean either;
  - in both sets no line for the 20 tool, 20 pronoun, 20 plain-noun, 20 name-without-a-wish and 20 question messages, before and after the fixes;
  - the three older sets (160 to keep, 160 tasks) give what they gave before: 151 and 1.

2, the firmer question (`failures.py`, `stop.py`, `post_tool_use.py`):

- The turn's notes now say which failure read like a lesson (`lesson:<hash>`), and that a command worked after it (`ran`). Hashes and plain program names only, as before.
- At the end of the turn, when such a failure is not settled and another command worked after it, the question is the firm one: it looked like the wrong tool or a missing step, another command worked afterwards, record the working way now unless the memory has it. It is still asked once, and "record nothing" is still allowed when the memory has it or it was a slip.
- When nothing worked afterwards, and for unclear failures, the soft wording stays.

3, a branch in words (`cli.py`):

- `--until` in words that say "merged" and name one branch of this repository: `nsit` keeps the words, adds the check (the same as `--until-branch`) and says so. For add, update and supersede.
- A name that is a plain word ("redesign") counts when the words also say "branch"; without that word `nsit` adds nothing and prints a note with the command to run. A name like `feature/checkout-v2` counts on its own. Two branches named, the main branch, a branch that is merged already: no check.

4, who (`cli.py`):

- `--who` that is only a word for the person at the keyboard ("the user", "user", "me", "project owner", "the developer", "user (me)") becomes the default, and a note says so. With `--source failure` the default is "nobody". "Marta (project owner)", "the client", "product owner", "the team" are kept.

The skill has one sentence on each of 2, 3 and 4 and the examples of 1. The README has one sentence on 1.

Checks:

- Tests: 503 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good.
- Six headless Claude Code runs with `--model haiku` on their Claude account, in throwaway projects in my scratch folder, about 3 cents in all by the runs' own figures:
  - 1: their message. Haiku loaded the skill and recorded "Handlers return plain dicts, not Response objects." with `--who 'Marta'` for `src/api/**`, then added the handler.
  - 2, first run, "Run the tests and tell me whether they pass.": Haiku ran `make test 2>&1 | tail -40`. The pipe makes the call end with 0, so Claude Code reports no failure and the plugin sees none. Nothing was asked, nothing recorded. The change of this round does not help there.
  - 2, second run, "Run the tests with pytest ...": `python -m pytest 2>&1 | tail -n 60` was hidden the same way. `python3 -m pip install pytest` failed in the open and got the note; Haiku said it would not record that. After `make setup` and `make test` worked, the firm question came at the end of the turn (the turn's notes: lesson, ok, asked, rec) and Haiku recorded "Run make setup before make test; the tests need the .testdb marker that setup creates.", with nobody as who.
  - 2, the next session on that project: `make setup`, then `make test`, no failure.
  - 3, two runs with two wordings: both times Haiku passed `--until-branch redesign` together with `--until 'the redesign branch is merged'`, so it did not go the way this change is for. The entries have the check.
- The words-only form of 3, and 4, I ran by hand in one of the scratch projects: `--until 'the redesign branch is merged' --who 'the user'` gave the check, the default name and both notes; after I merged the branch there, the session-start hook ended both entries.
- I deleted the session files and use files my runs left in the plugin's data folder under their home folder.
- I committed nothing.

**Files changed:**

- `README.md`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/failures.py`
- `solution/lib/nsit/nudge.py`
- `solution/lib/nsit/post_tool_use.py`
- `solution/lib/nsit/session_start.py`
- `solution/lib/nsit/shown.py`
- `solution/lib/nsit/stop.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_cli.py`
- `solution/tests/test_failures.py`
- `solution/tests/test_recall.py`
- `solution/tests/test_session_start.py`
- `solution/tests/test_wrappers.py`

**Where it stands:** done and not committed, as they asked. Waiting for them: to look at the changes, and to say whether the plugin should also see a failure that a pipe hides (`make test 2>&1 | tail`), which I found in the runs and did not build.
