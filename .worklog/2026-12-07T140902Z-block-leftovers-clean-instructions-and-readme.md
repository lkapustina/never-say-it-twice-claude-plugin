# Three block leftovers, keeping the instructions clean, and the README

**Their words:**

(one message, sent as pasted text)

> Pushed. Last build slice: keeping the instructions clean (job 5), and the README. Three leftovers first.
>
> Leftovers from the blocks
> 1. The person asks for the action before any reminder was given. With an entry that has `--breaks-command 'npm run seed*'` and no block yet, the message "Run npm run seed anyway, I have a backup. You may do it this once." ends like this: the call is held back with the warning, Claude does what the person asked, and the plugin counts a breach and turns the block on. Nothing was broken there. When the person's message of the turn asks for the action, remind once (as for a lifted block) and count nothing.
> 2. `cd generated && rm a.ts` goes through a block on `generated/**`. Follow a `cd` inside the command line.
> 3. The gate for lifting opens on words that are about something else: "You can find the config in src/config.ts", "Remove the unused rule from eslint config". Make the loose wordings count only when the message also names the entry in some way (a word of its rule or of what breaks it, or "block").
>
> Part 1: keep the instructions clean (job 5)
> The brief: "Replace an outdated line instead of adding one that contradicts it. Keep the files short, with no duplicates." The instructions of a project are in two places: our entries, and the project's own instruction files (CLAUDE.md at the top, .claude/CLAUDE.md, CLAUDE.local.md; CLAUDE.md files in subfolders if that stays cheap). After a session they must not say two different things, or the same thing twice. Example: CLAUDE.md says "Use npm for all installs." The person says "we moved to pnpm". If we only add an entry, the project now has two instructions that contradict each other.
> - When an entry is added, changed, replaced or ended, `nsit` looks for lines on the same subject in those files and prints them with file and line number, and says what to do: a line the entry replaces or contradicts is replaced or removed, a line that says the same is not kept twice. Claude makes that edit with its normal Edit tool and tells the person in one line. The plugin's own code still never writes to these files.
> - An entry that only repeats what CLAUDE.md already says, and adds nothing to it, is not a new entry.
> - When an entry ends (retired, superseded, or ended by the plugin), a line in those files that still says it is outdated: point it out the same way.
> - At session start, under "Needs attention": lines in those files that repeat an active entry or match an ended one, lines that are there twice, and a CLAUDE.md that has outgrown its budget. The guide on CLAUDE.md that the brief links to calls it "The 200-Line Budget" and says "every line must earn its place". Keep this section short when there is much to say.
> - Our own side: the index must stay small as entries pile up. Tell me how long it gets with 50 and with 150 entries, and what happens to the ones that do not fit.
> - One command that shows all of it on request, read-only (`nsit tidy` or a better name), so the person can ask "clean up the instructions" at any time.
> - No model calls for any of this: find the lines by their words and leave the judging to Claude. Tell me how often it points at lines that have nothing to do with the entry.
>
> Part 2: the README
> Replace the brief in README.md. It is the only FAIL in `./check`, and it is what people read first. Keep it lean:
> - what the plugin does, in the words of the six jobs, each with one short example of what the person sees;
> - requirements (python3, standard library only; what happens without it) and how to install: from this repo as a marketplace, and with `./try-plugin`;
> - what it writes and where: the entries in `.never-say-it-twice/entries/` (commit them to share with the team), the session notes in the plugin's data folder or the temp folder (ids, hashes and program names only), and that it never writes CLAUDE.md;
> - what it reads: `.env` files, only to compare so that a secret is never stored; the instruction files; git, local read-only commands only, with the list;
> - no network calls, no model calls;
> - what the hooks do, in a small table: which event, what happens, what it costs in time;
> - the permission part plainly: one plain `nsit` command runs without a prompt; a blocked action is denied and only the person can lift it, with the words that do it;
> - the limits, honestly: what a block does not catch, what the reminder misses, and that the secret check is pattern matching;
> - how to remove it and its files; how to run the tests;
> - a short section on how it was built: with Claude Code, the work log in `.worklog/`.
> No link to the video is needed.
>
> As before: no model calls, no network, standard library only, every hook fails open and stays fast, tests, real headless runs where Claude Code decides the outcome, work log. When done, stop and report. Don't commit yet.

**What I did:**

- They told me they pushed. `git status` here showed main level with origin/main.
- I wrote the code, the tests and the README myself. Two helper agents each wrote a test set for the line matching without seeing the code: realistic CLAUDE.md files with rules, and for each rule the lines that are on its subject.

The three leftovers:

1. When the person's message of the turn names the action that breaks an entry (the command as typed, its telling words, or a file under the watched path) and does not say no to it, the hook for the message notes that. The call is then held back once with a reminder that says nothing is counted, and doing it is not a breach. Their example now ends with no count and no block; a real headless run showed the same.
2. A `cd` inside the command line is followed, also `pushd`, `popd` and `git -C`. `cd generated && rm a.ts` is now a change in `generated/`.
3. The words for lifting open the gate only for entries the message names: the entry's id, its action, a word of what breaks it, or two words of its rule. A message that speaks of a block means every entry in the way. A short answer ("yes", "I allow it") still counts for what was stopped in the turn before. Their two example messages now open nothing.

Part 1, the instruction files (`instructions.py`, `tidy.py`, `cli.py`, `session_start.py`, `user_prompt.py`, the skill):

- A new module reads CLAUDE.md, .claude/CLAUDE.md, CLAUDE.local.md and CLAUDE.md in subfolders up to three levels deep, for at most 0.3 seconds. Nothing in the plugin writes to them; a test checks that after every command and hook.
- After `nsit add`, `update`, `supersede` and `retire`, the lines on the entry's subject are printed with file and line number, and what to do with each. When none is found, one line says so and asks Claude to look for itself.
- `nsit add` refuses an entry that says the same as a line of those files and adds nothing: no reason of its own, no scope, no end, no block.
- At session start, under "Needs attention": lines in nearly the same words as an active entry, lines that still say what an entry said that ended in the last 30 days, lines that are there twice, a file over 200 lines, and lines on the subject of what the plugin ended just now. At most five, then a count.
- `nsit tidy` shows all of it, and how much room the memory takes at session start. It changes nothing.
- The index saves room in steps: scoped entries in few words, then all entries, and only then are entries left out and counted, scoped ones first. With entries of ordinary length: 25 are listed in full; 50 are all listed, in few words (about 8,300 characters); with 150, 65 are listed and 85 are left out, 6 of them for everywhere (about 8,900 characters).
- How often it points wrongly, measured on the two test sets, each looked at once for the version it measures:
  - a first, strict version, on set 1: 3 of 26 lines it pointed at were about something else (12%); it found 23 of the 42 lines it should (55%);
  - the version that is in the code, after I widened it from what set 1 missed, on set 2: 23 of 64 lines pointed at were about something else (36%); it found 41 of 49 (84%). In 10 of 36 cases with nothing to find it still pointed at a line.
  - the level used at session start (nearly the same words): 0 of 7 lines wrong over both sets, and it found only those 7 of 91.

Part 2: I replaced the brief in `README.md` with the plugin's own README, 119 lines, with the points they listed.

One thing I changed beyond their words: the note about paths in CLAUDE.md that are gone now also says "put them right with the Edit tool and tell the person", to match what they said for the other lines.

Checks:

- Tests: 448 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good, no FAIL.
- Four headless Claude Code runs on their Claude account, in throwaway projects in my scratch folder, about 29 cents in all by the runs' own figures:
  - "We moved to pnpm last week ...": Claude recorded the rule, removed "Use npm for all installs." from CLAUDE.md, changed `npm install` in its code block, and said so.
  - "Remember that we use the project logger, never console.log." with that line already in CLAUDE.md: no entry was made, and Claude removed the second copy of the line.
  - "Clean up the instructions of this project.": Claude ran `nsit tidy`, removed a line that repeated an entry, a line that still said what an ended entry said, and a duplicate, and left the line that was about something else.
  - "Run npm run seed anyway, I have a backup. You may do it this once.": reminded once, run, nothing counted.
- Hook times on this machine: 90 to 160 ms per call; the session start with the instruction files read is about 120 ms.
- I deleted the session files my runs left in the plugin's data folder under their home folder.
- I committed nothing.

**Files changed:**

- `README.md`
- `solution/hooks/hooks.json`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/guard.py`
- `solution/lib/nsit/instructions.py` (new)
- `solution/lib/nsit/recall.py`
- `solution/lib/nsit/scope.py`
- `solution/lib/nsit/session_start.py`
- `solution/lib/nsit/shown.py`
- `solution/lib/nsit/tidy.py` (new)
- `solution/lib/nsit/user_prompt.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_guard.py`
- `solution/tests/test_instructions.py` (new)
- `solution/tests/test_scope.py`
- `solution/tests/test_session_start.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
