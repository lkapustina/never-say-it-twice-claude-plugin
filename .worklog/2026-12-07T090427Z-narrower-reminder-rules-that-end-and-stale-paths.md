# A narrower reminder, rules that end by themselves, and stale paths

**Their words:**

(one message, sent as pasted text)

> Pushed. Two leftovers, then the next slice.
>
> 1. The reminder line fires too often. I tried 20 ordinary task messages and 8 got it: "Why does this always fail on CI?", "The function should never return None; raise ValueError.", "Use a dict rather than a list for the lookup in this function.", "By default the limit should be 50 in this endpoint." My list was too wide. Drop the words that are common in plain task requests when they stand alone (always, never, must, instead of, rather than, prefer, by default, next time, every time, each time). Keep the phrases that speak about the project or about later: "from now on", "we agreed", "Marta decided", "remember that", "I told you", "no longer", "we switched to". Add a few it misses today: "that's our convention", "let's keep", "the team wants". Say in the line that a request about the task at hand only is not an entry. Check with one headless run that "The function should never return None; raise ValueError." stores nothing.
> 2. "Use token abc123def456 for the mailer sandbox." is saved. Refuse a value with digits right after token, key or secret.
>
> Then the slice: a rule ends when it should, and a rule that no longer fits the code is noticed.
>
> 3. Until. When an entry's until is a date and that day has passed, the plugin ends the entry itself at session start and says so in that session's index. The skill turns "until Friday" into a date. Add a way to give a condition the plugin can check by itself, without the network: a branch is merged or gone, a tag exists, a path exists or is gone. Check those at session start and when I send a message; when one is met, end the entry and tell Claude. A condition in free text stays as it is, with one addition: when my message reads like that condition has happened ("the redesign is merged"), add a note that names the entry and asks Claude to check and end it.
> 4. Stale. At session start, find the active entries whose paths match no file any more and mark them in the index. Where git shows the files were renamed, name the new place. Claude then updates the entry's paths or ends it, and tells me. Do the same for file paths named in the project's CLAUDE.md: list the ones that no longer exist so that Claude can propose an edit. The plugin never edits CLAUDE.md itself.
>
> An entry the plugin ends keeps its file, with the status, the day and the reason. As before: no model calls, no network, every hook fails open. Check with headless runs that an entry with a past date is gone from the index and reported, and that a folder renamed with git mv is noticed in the next session. Stop after that and tell me what changed. Don't commit yet.

**What I did:**

- They told me they pushed. `git status` here showed main level with origin/main.
- I did all of this myself; no helper agents this time.

1, the reminder line (`solution/lib/nsit/nudge.py`):

- I took out the words they listed when they stand alone, and also, by the same measure, "don't <verb>", "make sure", "don't forget", "remember to", "that's wrong", "no more", and "leave X alone" without "until" or "for now". I kept the phrases they listed and added "that's our convention", "let's keep" and "the team wants".
- "we use", "we always", "we never" and the like do not count after a question or what-if word ("should we always ...", "if we switched ...").
- The line now ends with: "A request about the task at hand only is not an entry: for that, record nothing."
- When the message names a day something holds until ("until Friday"), the line asks for `--until YYYY-MM-DD` and gives today's weekday and date.
- I tried 40 ordinary task messages of my own (their four among them): none gets the line. Of 30 decision messages all get it.

2, the token (`solution/lib/nsit/secretscan.py`):

- A word with a digit in it right after "token", "key" or "secret" is refused. Their sentence is a test. Not refused: plain numbers, dates, versions, names like sha256 or ed25519, variable names like STRIPE_TOKEN_2, and keys of data ("the cache key user42").

3, until (`until.py`, `gitlocal.py`, `cli.py`, `session_start.py`, `user_prompt.py`, `store.py`):

- A day: `--until 2026-12-11`. The entry holds through that day. At the first session start after it, or at the first message after it, the plugin ends the entry and says so (a section "Ended at the start of this session" in the index, or a note next to the message). `nsit` refuses a day that has already passed and answers with the weekday of the day, so that a wrong "Friday" shows.
- A condition the plugin checks itself: `--until-branch NAME` (merged into the main branch, or gone), `--until-tag NAME`, `--until-path PATH`, `--until-gone PATH`. Kept in the entry as `until_check`. Checked at session start and at every message. `nsit` refuses one that is already met or cannot be checked there.
- For a branch the entry also notes where the branch stood (a short commit id). With that, "gone" is told apart from "this copy of the repository never had the branch": such a copy ends nothing.
- git is only asked with seven read-only commands, all answered from the repository on the machine (a test holds the list). No fetch, no network.
- An ended entry keeps its file: `status: expired`, `ended: <day>`, `ended_why: "Ended by the plugin: ..."`. "expired" is a new status next to "superseded" and "retired".
- Words stay words. When a message reads as if the condition has happened, a note names the entry and asks Claude to check and end it. Once per session per entry; a question, a plan or a "not yet" gets no note.
- The skill now says how to turn "until Friday" into a date and lists the four conditions.

4, stale (`stale.py`, `session_start.py`):

- At session start an active entry is marked in its index line, and listed under "Needs attention", when one of its paths matches no file. Where git shows a rename (committed, or done with `git mv` and not committed yet), the new place is named.
- A path that matched no file when the entry was written is noted in the entry as `paths_to_come` and is not marked: that entry is about files yet to come. `nsit` says so when it saves. They did not ask for this; I added it so that such an entry is not marked in every session.
- CLAUDE.md (and `.claude/CLAUDE.md`): paths it names that are gone are listed, with the new place where git shows one. In a git repository only paths git once had are listed, so "and/or" or "owner/repo" are not. The plugin changes neither CLAUDE.md nor the entry.

Checks:

- Tests: 316 pass on Python 3.12. `claude plugin validate solution` passed with the same warnings as before. `./check`: one FAIL (README is still the challenge brief).
- Six headless Claude Code runs on their Claude account, in throwaway projects in my scratch folder, about 29 cents in all by the runs' own figures.
  - "The function should never return None; raise ValueError.": the first run stored an entry. The reminder line was not the cause: the skill's description named "never" as a reason to use it. I changed the description, the skill text and the index text to say that a request about the task at hand is not an entry. The second run stored nothing. A control run with "We never return None from lookup functions in this codebase, we raise ValueError." stored the rule.
  - An entry with the end date 2026-12-04: gone from the index, reported under "Ended at the start of this session", its file now says expired; Claude said so in its answer.
  - A folder renamed with `git mv` and committed: the index marked the entry and named `src/http`; asked only to add a file, Claude updated the entry's path, put the new file in the new folder with the rule's header, and proposed the CLAUDE.md edit without making it.
  - "Don't touch src/billing until Friday, the auditors are in there." was stored with `--until 2026-12-11`.
- The runs left two small session files in the plugin's data folder under their home folder. I deleted them.
- I committed nothing.

**Files changed:**

- `solution/lib/nsit/nudge.py`
- `solution/lib/nsit/secretscan.py`
- `solution/lib/nsit/until.py` (new)
- `solution/lib/nsit/gitlocal.py` (new)
- `solution/lib/nsit/stale.py` (new)
- `solution/lib/nsit/store.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/session_start.py`
- `solution/lib/nsit/user_prompt.py`
- `solution/lib/nsit/scope.py`
- `solution/lib/nsit/pre_tool_use.py`
- `solution/hooks/hooks.json`
- `solution/skills/remember/SKILL.md`
- `solution/tests/helpers.py`
- `solution/tests/test_until.py` (new)
- `solution/tests/test_stale.py` (new)
- `solution/tests/test_cli.py`
- `solution/tests/test_plugin_files.py`
- `solution/tests/test_recall.py`
- `solution/tests/test_secretscan.py`
- `solution/tests/test_session_start.py`
- `solution/tests/test_store.py`
- `solution/tests/test_wrappers.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
