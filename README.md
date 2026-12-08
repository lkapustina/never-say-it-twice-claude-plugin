# never-say-it-twice

A Claude Code plugin that gives Claude a memory of the project it works in. What you agree in passing, why a habit exists, what failed and what worked instead: Claude keeps it as small files in the project, and gets the right one back at the moment it matters. Entry for the Proxify "Never say it twice" challenge.

## What it does

| Job | What you see |
|---|---|
| Remember what was agreed, and why | You say "From now on we squash-merge, Marta decided that yesterday: one commit per change." Claude answers "Kept in the project memory: squash-merge pull requests" and writes one file with the rule, the reason, who and when. The next session starts with it. |
| Know when a rule stops applying | "Don't touch src/billing until Friday" becomes an entry that holds through Friday. The first session after it starts with "The plugin ended: Leave src/billing alone, its end date has passed." An end can also be a branch that gets merged, a tag, or a file that appears or goes. After `git mv src/api src/http`, an entry for `src/api/**` is marked stale and Claude moves it to the new place. |
| Apply a rule only where it belongs | A rule for `src/api/**` is one line at the start of a session, and comes in full the first time Claude reads or changes a file there. A rule for `npm test` comes with that command: as a note with its result, or, when the session could not know the rule yet, held back once before it runs. Elsewhere it is not brought up. |
| Learn from what went wrong | `npm test` fails because the project uses pnpm, and `pnpm test` works. Claude records that without being told. The next session runs `pnpm test` first. |
| Keep the instructions clean | `CLAUDE.md` says "Use npm for all installs" and you say "we moved to pnpm". Claude records the new rule and removes the old line from `CLAUDE.md`, and tells you in one line. Ask "clean up the instructions" and `nsit tidy` lists what is said twice or two ways. |
| Stop a rule being broken again | "You did it again: you edited generated/ by hand." From then on such an edit is denied in every session: "Blocked by the never-say-it-twice plugin", with the rule, the reason and what to do instead. Only you can lift it. |

## Requirements and install

- Claude Code on macOS, Linux, or Windows through WSL. Plain Windows is not tested.
- Python 3.8 or newer, as `python3` or `python`. Only the standard library is used: nothing to install.
- Without Python a session still works: the stored entries are shown at the start with plain shell, the other hooks do nothing, and the skill tells Claude how to keep entries by hand.

Install from this repository as a marketplace, inside Claude Code:

```
/plugin install never-say-it-twice --marketplace lkapustina/never-say-it-twice-claude-plugin
```

Or try it on a project without installing, with nothing of your own setup loaded:

```bash
./try-plugin ~/some-project
```

## What it writes, and where

- **The entries**: one markdown file each, in `<project>/.never-say-it-twice/entries/`. Plain text you can read, edit and delete. Commit the folder to share the memory with your team. An entry that ends keeps its file, with the day and the reason.

  ```
  ---
  id: run-tests-pnpm-test-never-npm
  status: active
  rule: "Run the tests with pnpm test, never npm test."
  why: "This is a pnpm workspace; npm cannot resolve the workspace packages."
  who: "Ada Example"
  when: 2026-12-07
  applies: scoped
  commands: ["npm test"]
  until: ""
  source: "failure"
  ---
  ```

- **Session notes**: small files in the plugin's data folder that Claude Code provides (`~/.claude/plugins/data/…/sessions/`), or in `$TMPDIR/never-say-it-twice-<user id>/sessions/` when there is none. They hold entry ids, hashes, plain program names and Claude Code's ids of a turn or a tool call: which entry a session was already given, which program failed in this turn. Never a message, a command line or a command's output. Files older than 14 days are removed.
- **How often an entry came up**: one small file per project in the same data folder (`projects/`), named by a hash of the project's path, with entry ids, days and counts.
- **Nothing else.** The plugin's own code never writes `CLAUDE.md` or any other file of the project. When a line there is outdated, Claude edits it with its normal Edit tool, like any other change, and tells you.

It never keeps a secret: an entry that looks like it holds a key, a token, a password or a value from an `.env` file is refused before it is written, and an entry file that holds one is not shown to Claude.

## What it reads

- The entries, and the project's instruction files: `CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, and `CLAUDE.md` in subfolders up to three levels deep.
- `.env` files (`.env`, `.env.*`, `*.env`, `.envrc`, `.npmrc`, `.pypirc`, up to three levels deep) and environment variables whose names look like a secret's (token, key, password and the like): only to compare, so that such a value is never stored. The values stay in memory for that one check.
- git, with read-only commands that are answered from the repository on your machine: `rev-parse`, `symbolic-ref`, `for-each-ref`, `merge-base`, `cat-file`, `log`, `diff`, and `git config user.name` for who decided. No fetch, pull or push.
- What Claude Code hands a hook: your message, the tool call that is about to run, the exit code and output of a failed command. This is looked at and not kept.

**No network calls and no model calls.** Everything is pattern matching in plain Python that you can read in `solution/lib/nsit/`.

## How it works

Three parts: hooks, one skill (`never-say-it-twice:remember`, which tells Claude when and how to record), and one command, `nsit`, which is the only thing that writes entries: it checks each one, refuses secrets and duplicates, and writes the file.

| Hook | What happens | Time |
|---|---|---|
| SessionStart | Ends entries whose day or condition has come. Shows the index of active entries, and under "Needs attention" what is stale, what `CLAUDE.md` repeats, what has not come up for a month, and what could not be loaded. | 125 ms |
| UserPromptSubmit | Ends entries that are due. Brings up entries for the kind of work the message names. Adds one line when the message reads like a decision or a correction. Notes whether the message asks to lift a block. | 170 ms |
| PreToolUse (Bash, Read, Edit, Write, NotebookEdit, Grep, Glob) | Lets one plain `nsit` command run. Brings up the entries for this file or command, as a note; a command is held back once only when the session could not know its entry: in the last 20 minutes the entry was neither in this session's index nor saved by this session itself. Holds back or denies an action that breaks a rule. | 135 ms |
| PostToolUse (Bash, Edit, Write, NotebookEdit) | Counts a broken rule once the action has really run. Notes the id of an entry the session has just saved. Notes that a program which failed earlier works now. Reads the output of a call whose line hides the exit code (a pipe, `;`, `||`) for signs of a failure. | 135 ms |
| PostToolUseFailure (Bash) | When the failure looks like the wrong tool or a missing step, asks Claude to record what works. | 135 ms |
| Stop | Once per turn, when a command failed and nothing was recorded, asks whether there is a lesson. Not when a file was edited and the command then worked: that was the code. | 95 ms |

Times are per call, measured on a Linux laptop with Python 3.12 in a small project. Every hook fails open: on any error the session goes on as if the hook were not there.

The index stays under Claude Code's limit for a hook's output. Up to about 25 entries of ordinary length are listed in full. Beyond that, scoped entries are given in few words (each still comes in full when Claude touches what it is about), then all entries. When even that does not fit, from roughly 60 entries on, the rest are counted and not listed, scoped ones first, and Claude is told to say so.

## Permissions

- **`nsit` runs without a prompt** when the Bash call is exactly one `nsit` command: nothing chained or piped, no redirection, nothing for the shell to expand. That is what makes the memory work where nobody can answer a prompt. In any other form it is asked about like any command.
- **A rule that names what breaks it** (`--breaks-command 'git push * main'`, `--breaks-path 'generated/**'`) is watched. The first time in a session the action is held back once, as a reminder. Done anyway, it is noted on the entry and the block goes on. When you say a rule was broken again, or ask for a block, Claude turns it on at once.
- **A blocked action is denied** every time, in every session. Claude Code honours a hook's deny in every permission mode. Reading is never denied.
- **Only you can lift it.** Claude cannot unblock, change or end such an entry, or edit its file, unless your message of that turn asks for it and names the rule or speaks of a block: "Lift the block on generated/", "You may push to main this once", "Retire the rule about generated files". After Claude asked, a short "yes" or "I allow it" is enough. So is a plain permission ("I allow it this once", "you may", "go ahead and …") for a rule the session has already had in front of it. In your own terminal, `nsit unblock <id> --why '…'` always works.
- When your own message asks for the action ("run npm run seed anyway"), it is reminded once and not counted.

## Beyond the six jobs

- A failed command becomes an instruction without anyone typing a rule, also when it only worked after another step, and when a pipe hid the failure (`make test 2>&1 | tail -20`).
- The entries are plain files in the project: a teammate who pulls the repository and has the plugin gets the same memory, with who decided what.
- A rule ends by itself: on a day, when a branch is merged or gone, when a tag exists, when a path appears or goes.
- A stale path is named together with the place git says it moved to.
- A rule is backed by a check: the block, with an allowance for one turn, lifted only by the person.
- Entries that never come up: the plugin counts how often each scoped entry is given, and `nsit tidy` lists the ones not seen for a month as candidates to retire. You decide.
- Values are compared with `.env` files, so that a secret is never stored.
- A reduced mode without Python: the entries are still shown at the start of a session.

## Limits

- **A block is not a sandbox.** It does not see a command run inside a script, a Makefile target, `xargs` or another program, a file changed by a program whose command line does not name it (`git reset --hard`, a generator), a wording the pattern does not cover (`git push origin HEAD:main`), or tools other than Bash, Edit, Write and NotebookEdit.
- **The reminder to record is pattern matching.** On messages written for the test it caught about three of four that should be recorded, and almost no plain task request. A wish passed on from a named person ("Marta wants handlers to return plain dicts") gets the line too; about half of the messages where a named person wants something for the task at hand only get it as well. It misses a standing order that reads like a task ("Do not add comments that restate the code"). Claude is also told at the start of each session what is worth recording.
- **Finding lines in `CLAUDE.md` is word matching.** After a new entry it found 84% of the lines on the same subject in a test set, and about one line in three it pointed at was about something else; Claude reads them and decides. Paraphrases that share no word are missed.
- **The secret check is pattern matching** too: known key formats, values that look random, values from `.env` files, wordings like "the password is …", and a password or token typed as a command-line argument (`--password …`, `mysql -p…`, `docker login -p …`, `curl -u name:…`). It can refuse a harmless value, and a secret in an unusual shape can get through: a short option of a program it does not know, for one.
- **A failure behind a pipe is found by its output.** `make test 2>&1 | tail -20` ends with 0, so the plugin reads the output for what only a failed program prints (`make: *** … Error 1`, "command not found", "No module named", a test runner's line for a failed run). On a test set written for it, it saw 42 of 50 hidden failures and took 3 of 60 good calls for one; those three were linter reports, which no longer count. A program that fails without such a sign is missed.
- A failed command is asked about only when its output looks like a lesson or it stays unsolved in the turn; a lesson hidden in an ordinary test failure is not noticed.
- Tested on Linux with Python 3.12 and bash. The code is written for Python 3.8 and POSIX sh; macOS and zsh were not run.

## Remove it

```
/plugin uninstall never-say-it-twice
```

Then delete `.never-say-it-twice/` in a project if you no longer want its memory (the entries are plain markdown, you can also keep them), and the session notes folder named above.

## Tests

```bash
python3 -m unittest discover -s solution/tests
```

About 550 tests, standard library only. `./check` checks the repository before hand-in.

## How it was built

With Claude Code, during the five days of the challenge, slice by slice: I wrote what each slice had to do and decided the open questions, Claude wrote the code and the tests, and each slice was tried in real headless Claude Code sessions in throwaway projects before I agreed to a commit. `.worklog/` has one entry per reply: my messages word for word, what was done, which files changed and where it stood.
