# Fixes from real runs, entries that never matter, and a README section

**Their words:**

(one message, sent as pasted text)

> Pushed. This is a round of fixes from real runs, then one extension and a README section.
>
> I played 17 scripted moments through as real headless sessions, on a small sample project the plugin had not seen. All six jobs gave the right outcome. What the runs showed:
>
> Fixes
> 1. A hold-back looks like a failure. In one run the lesson "run make setup before make test" was in the index, Claude ran `make setup && make test`, which already follows it, and the plugin held the call back. In the run's result that is a denied call, and whoever counts denied calls sees a failure where there is none. Change it for entries that only apply to a command (`--command`): hold the command back only when this session has not been given the entry lately, meaning it was not in this session's index (left out for room, or written since), or the index was given more than 20 minutes ago. Otherwise let the call through and give the entry as a note with the result, once. Entries that name what breaks them stay as they are: the reminder and the block are the point there. Update the skill and the README where they describe this.
> 2. A lesson can be lost when the command works afterwards. `make test` failed ("the test database is missing"), `make setup` was run, `make test` passed. The plugin counts that failure as settled and asks nothing. Claude recorded the lesson by itself in my runs, but it should not rest on that. When a program failed and worked later in the same turn, and no file was changed with Edit, Write or NotebookEdit in between (so it was not the code that got fixed), ask at the end of the turn if nothing was recorded. Same question, once.
> 3. How a lesson is worded. One lesson read "Run tests with make test, not pytest; if it says the test database is missing, run make setup first". The next session ran `make test`, failed the same way, then ran setup. Another read "Run make setup once before make test on a fresh checkout", and the next session did not fail. Say in the skill: word a lesson as what to do from the start, so that following it avoids the failure, not as what to do once it has failed again.
> 4. Who a lesson is from. With `--source failure` and no `--who`, the entry gets the git user's name, as if that person had decided it. Nobody decided it. Use a default that says so.
> 5. Why a block is on. With `--block` on a new rule the entry says "The person said the rule was broken again", also when the person only asked for a block ("Record it so that it cannot be done by habit"). Make the default true in both cases, or let Claude give the reason.
> 6. After code moved, Claude changed an entry's scope to `src/http/**`, but its rule still read "Every handler in src/api/ ...". When `nsit update` changes the paths and the rule's wording still names an old one, say so in the output.
> 7. In one run Claude sent `nsit retire ...; git ls-files; ...` as one call, Claude Code refused the nsit part, and a turn was lost. The skill says to run nsit alone, but the skill had not been loaded for that retire. Put that sentence in the index paragraph too.
> 8. `nsit tidy` did not find "Commit messages are written in the imperative mood." and "Write commit messages in the imperative mood." as one thing said twice. For `nsit tidy`, which runs on request, use the wider level for lines said twice.
> 9. Look for `python3`, then for `python` if that is version 3.8 or newer. In the README say: macOS, Linux, or Windows through WSL; plain Windows is not tested.
> 10. The description in plugin.json and marketplace.json is still "My entry for the Never say it twice challenge." Write one real sentence that says what the plugin does.
> 11. PyCharm made a `.idea/` folder at the top of the repo. Add it to .gitignore and never commit it.
>
> Extension: entries that never matter
> The brief lists "Retire instructions that never matter" as an idea for going further.
> - The hooks already know when an entry comes up: given in full for a file, a command or a task word, held back, or blocked. Keep for each entry how often that happened and on which day last. Keep it per project in the plugin's data folder, not in the entry files: those are committed and should not change every session. Entry ids, counts and days only.
> - `nsit tidy` lists scoped entries that have not come up for 30 days, and are older than that, as candidates to retire, with the count and the last day. At session start one line under "Needs attention" when there are any.
> - Nothing is retired by the plugin: Claude proposes it and the person decides. Entries for everywhere are not judged this way, they are always listed.
>
> README: beyond the six jobs
> Add a short section that lists what goes beyond the six jobs, one line each, so it is easy to find: a failed command becomes an instruction without anyone typing a rule; rules that end by themselves on a day, a branch, a tag or a path; a stale path with the place git says it moved to; a rule backed by a check (the block, with a one-turn allowance, lifted only by the person); entries that never come up; values compared with .env so that a secret is never stored; a reduced mode without Python. Keep the whole README lean.
>
> As before: no model calls, no network, standard library only, every hook fails open and stays fast, tests, real headless runs where Claude Code decides the outcome, work log. When done, stop and report. Don't commit yet.

**What I did:**

- They told me they pushed, and that they played 17 scripted moments through as headless sessions of their own. `git status` here showed main level with origin/main.
- I did all of this myself; no helper agents this time.

The eleven fixes:

1. At session start the hook now notes which entries the index listed. A command is held back for a `--command` entry only when that entry was not in the session's index, or the index is more than 20 minutes old, or the call comes from a subagent. Otherwise the call goes through and the entry comes as a note with the result, once. Entries that name what breaks them are held back as before. The skill and the README say so.
2. A failure is no longer settled just because the same program worked later. It is settled when a file was edited with Edit, Write or NotebookEdit in between, or when something was recorded. A program that failed and worked again with no file edited is asked about at the end of the turn, once. For this the PostToolUse hook notes `edit` in the turn's notes. I went one step beyond their words: a failure whose output reads like a test or compiler report is now noted too, and asked about only in that same case (it worked again with no file edited). Their own example needs this: the failing tests print a traceback there.
3. The skill, and both questions the plugin asks after a failure, now say: word a lesson as what to do from the start, so that following it avoids the failure.
4. With `--source failure` and no `--who`, the entry says `who: "nobody: learned from a failed command"`.
5. `--block` turns the block on and counts nothing; its default reason is "Turned on with --block, without a counted breach." A new `--broken` counts a breach and turns the block on, with the reason "The person said the rule was broken again." A new `--block-why` lets Claude give the reason. The reminder line and the skill use `--broken` for "you did it again".
6. `nsit update` says so when it takes a path away and the rule, the reason or "instead" still name that place.
7. The index paragraph now says to run every `nsit` command as one Bash call on its own.
8. `nsit tidy` finds lines said twice in other words; their two sentences are a test. The session-start list keeps the strict level.
9. The wrappers look for `python3`, then for `python`, and take the first that is 3.8 or newer.
10. `plugin.json` and `marketplace.json` have a real description.
11. `.idea/` is in `.gitignore`.

The extension, entries that never matter (`usage.py`):

- Each time an entry is given in full, held back or blocks a call, that is noted, at most once per session and entry, in one file per project in the plugin's data folder. The file is named by a hash of the project's path and holds entry ids, days and counts only. The entry files do not change.
- `nsit tidy` lists scoped entries that are older than 30 days and have not come up for 30 days, with the count and the last day, as candidates. Nothing is judged until counting has run for 30 days in that project. The index has one line when there are any. Nothing is retired by the plugin.
- So that `nsit tidy` finds the file, the session-start hook passes the data folder's path on to the session's shell. In a terminal outside Claude Code `nsit tidy` does not know that folder and says nothing about use.

The README has the new section "Beyond the six jobs" with their seven lines, the Python and WSL sentence, the new hold-back behaviour and the use file. It is 130 lines.

Checks:

- Tests: 483 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good.
- Five headless Claude Code runs on their Claude account, in throwaway projects in my scratch folder, about 32 cents in all by the runs' own figures:
  - the lesson "run make setup before make test" in the index, then "Run the tests": `make setup && make test` ran, no denied call;
  - `make test` failing on a missing test database, then passing after `make setup`: Claude recorded the lesson by itself, worded as what to do from the start, with nobody as who;
  - the same with Claude told not to write to the memory on its own: the question at the end of the turn came once, and Claude recorded nothing and gave its answer again;
  - "Record it so that it cannot be done by habit": `--block` with a reason, no breach counted;
  - "Clean up the instructions" with an entry that had not come up since September: `nsit tidy` listed it, Claude proposed to retire it and did not.
- For the last run I put a use file for the scratch project into the plugin's data folder under their home folder. I deleted it afterwards, with the session files and use files my runs left there.
- Hook times on this machine: 95 to 170 ms per call.
- I committed nothing.

**Files changed:**

- `.claude-plugin/marketplace.json`
- `.gitignore`
- `README.md`
- `solution/.claude-plugin/plugin.json`
- `solution/bin/nsit`
- `solution/hooks/run.sh`
- `solution/lib/find-python.sh`
- `solution/lib/nsit_main.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/failures.py`
- `solution/lib/nsit/guard.py`
- `solution/lib/nsit/instructions.py`
- `solution/lib/nsit/nudge.py`
- `solution/lib/nsit/post_tool_use.py`
- `solution/lib/nsit/recall.py`
- `solution/lib/nsit/session_start.py`
- `solution/lib/nsit/shown.py`
- `solution/lib/nsit/stop.py`
- `solution/lib/nsit/tidy.py`
- `solution/lib/nsit/usage.py` (new)
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_cli.py`
- `solution/tests/test_failures.py`
- `solution/tests/test_guard.py`
- `solution/tests/test_instructions.py`
- `solution/tests/test_plugin_files.py`
- `solution/tests/test_recall.py`
- `solution/tests/test_session_start.py`
- `solution/tests/test_usage.py` (new)
- `solution/tests/test_wrappers.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
