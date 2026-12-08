---
name: remember
description: Record a decision, rule, habit or lesson of this project in its memory, so that later sessions know it without being told again. Use when the person agrees or decides something for the project (even in passing), says "from now on", "we always", "we never" or "leave X alone until Y", explains why something is done a certain way, corrects how you work, says a rule was broken again ("you did it again"), or when a command failed and you found out how the project really works. Not for a request that is only about the task at hand, even when it says "always" or "never" ("this function should never return None"). Also use to change, replace or end an entry that is outdated, contradicted, marked stale, or whose condition has been met, to turn on, or at the person's request lift, the block of a rule, and when the person asks to clean up or tidy the project's instructions (CLAUDE.md and the memory).
---

# Keeping the project memory

This project has a memory: one small markdown file per entry in `.never-say-it-twice/entries/`. The active entries are shown to Claude at the start of every session, so something said once does not have to be said again.

You write the memory with one command, `nsit`. It checks each entry, refuses duplicates and secrets, and writes the file. While `nsit` works, don't create or edit entry files yourself.

Run every `nsit` command on its own: one command per Bash call, with nothing chained before or after it (no `&&`, `||`, `;`, pipes or redirections) and nothing for the shell to fill in (no `$VARIABLE`, `$(…)` or backticks: write the text itself, in single quotes). Run like this, `nsit` needs no permission prompt; in any other form the call is asked about, or refused where nobody is there to answer. Only if the shell answers that `nsit` is not found, run the same command again by its full path, `"${CLAUDE_PLUGIN_ROOT}/bin/nsit"`.

## What is worth an entry

Keep what a later session would otherwise get wrong:

- a decision or agreement, with its reason
- a rule or habit of this project ("we always…", "we never…")
- a temporary restriction ("leave that page alone until the redesign is merged")
- a correction to how you worked
- how the project really works, learned from something that failed

Leave out what only matters for the task in hand, what the code or `CLAUDE.md` already says, and your own guesses. Record it when it is said; don't wait for the end of the session.

An instruction about the code you are working on right now is part of the task, not a rule of the project, even when it says "always", "never" or "must". "This function should never return None; raise ValueError" is a task: do it and record nothing. "We never return None from lookups, we raise" is a rule: record it. When you cannot tell which it is, treat it as part of the task.

## First look for an entry on the same subject

The start of the session listed the active entries, and `nsit list` shows them again. If one is about the same thing, change it instead of adding another:

| Situation | Command |
|---|---|
| The same rule, with better wording, another reason or another scope | `nsit update <id> …` |
| The rule changed, and the new one replaces the old | `nsit supersede <id> --rule '…' --why '…'` |
| It no longer applies, or its "until" has happened | `nsit retire <id> --why '…'` |

`nsit update` keeps who decided the entry and when, so it is not for a decision that changed. When its `--rule` says something else than the entry does (a number, a version or a day that changed, a "not" added or taken away, a new reason with other words), `nsit` changes nothing and prints the `nsit supersede` line to run instead.

Never leave two active entries that contradict each other.

## Adding an entry

```bash
nsit add --rule 'Run the tests with pnpm test, never npm test.' \
         --why 'The lockfile is pnpm'\''s and npm rewrites it.' \
         --command 'npm test'
```

```bash
nsit add --rule 'Leave the pricing page alone.' \
         --why 'The redesign will replace it.' --who 'Anna' \
         --path 'src/pages/pricing/**' --until-branch redesign
```

```bash
nsit add --rule 'No deploys.' --why 'The audit is running.' \
         --command 'npm run deploy' --until 2026-12-11
```

```bash
nsit add --rule 'Never edit generated/ by hand; change the schema and run make gen.' \
         --why 'The generator overwrites the files.' \
         --breaks-path 'generated/**' --instead 'Run make gen.'
```

- `--rule`: the instruction in one sentence, worded as you would want to be told it next session. At most 200 characters.
- `--why`: the reason, in the person's words where you can. If they gave none and the conversation does not show one, write `not stated`; don't invent a reason. At most 300 characters.
- Where it applies. Pick the narrowest scope that is true; each of the first three can repeat.
  - `--path GLOB`: files or folders, counted from the top of the project, such as `'src/billing/**'`. A name without a slash, such as `'*.sql'` or `'migrations'`, matches at any depth.
  - `--command TEXT`: the first words of a shell command it is about, such as `'npm test'` or `'git push'`. `'npm test'` also covers `npm test --watch`, but not `npm run test`: give each form its own `--command`.
  - `--task WORD`: a kind of work, in the word the person would use when asking for it, such as `release` or `migration`
  - `--everywhere`: only when it holds for all work in the project

  A scoped entry is listed in one line at the start of every session, and given to you again the first time you read or change a matching file, run a matching command, or get a message with the task word. A matching command runs, and the entry comes as a note with its result, when you have the entry in front of you: it was in this session's list at the start, or you saved it yourself in this session (`nsit add`, `update` or `supersede`), in the last 20 minutes. It is held back once, so that you read the rule before it runs, when you could not have it in front of you: someone else wrote the entry since the session started, it was left out of the list for room, that was more than 20 minutes ago, or you are a subagent. Then run it again, changed if the rule asks for it. A `*` in `--command` works as in `--breaks-command` below.
- When it ends. Always give an end for anything temporary, so a one-day remark does not become a permanent rule. Use the first form that fits:
  - `--until YYYY-MM-DD`: a day. When the person names a day or a length of time ("until Friday", "for two weeks", "till the end of the month"), work the date out from today's date and pass it alone, with no other words. The entry holds through that day, and the plugin ends it by itself after it. `nsit` answers with the weekday of the date: check it against what the person said, and if it is off, correct it with `nsit update <id> --until YYYY-MM-DD`.
  - A condition the plugin can check by itself, on this machine. It looks at the start of every session and at every message, ends the entry when the condition is met, and tells you:
    - `--until-branch NAME`: the git branch is merged into the main branch, or is gone
    - `--until-tag NAME`: the git tag exists (`'v2.*'` for any tag of that form)
    - `--until-path PATH`: the file or folder exists
    - `--until-gone PATH`: the file or folder is gone

    You can give the person's own words next to it with `--until '…'`. If `nsit` answers that the condition cannot be checked or is met already, give the end in words instead. When `--until` alone is words that name a branch of this repository and say it is merged (`'the redesign branch is merged'`), `nsit` adds the check itself and says so; `--until-branch` is still the sure way.
  - `--until 'TEXT'`: anything else, in words, such as `'the client signs off'`. Only a person can tell when that has happened: when you learn that it has, end the entry with `nsit retire`.
- `--when YYYY-MM-DD`: the day it was decided. Leave it out only when it is being decided now, in this conversation: it then defaults to today. When the person says it was decided earlier ("yesterday", "last week", "on Monday", "in the March planning"), work that day out from today's date and pass it; never let today's date stand for an earlier decision. For a vague time, pass the nearest day you can work out: seven days back for "last week", the first of the month for "in March".
- `--who NAME`: who decided or said it. When the person tells you it came from someone else ("Marta decided…", "the client wants…"), pass that name: `--who 'Marta'`. Add a role only when the person gave one ("our tech lead Marta decided…" gives `--who 'Marta, tech lead'`); never make one up, and never add "with the user". A wish that is passed on counts as a decision of that person: "Marta wants handlers to return plain dicts", "Oleg asked us to keep the v1 endpoints", "Anna prefers one commit per PR". Leave `--who` out only when the person you are talking to decided it themselves; it then defaults to the git user. Do not pass a word for that person in its place ("the user", "me", "project owner", "the developer"), and do not pass "not stated" or "unknown" when the message names nobody: neither is a name, and `nsit` then uses the default and says so. With `--source failure` leave it out too: nobody decided a lesson, and the entry then says so.
- `--source TEXT`: where it came from: `chat` (the default), `correction`, `failure`, or the file it was moved from, such as `CLAUDE.md`.
- What breaks it, when the rule forbids an action. This is not the same as where it applies: a command a rule applies to is often the right one to run.
  - `--breaks-command TEXT`: a command that breaks the rule when it runs, such as `'npm install*'` or `'git push * main'`. A `*` inside a word is a wildcard; a `*` on its own stands for any words, also none. Can repeat.
  - `--breaks-path GLOB`: files that break the rule when they are changed, such as `'generated/**'`. Reading them stays allowed. Can repeat.
  - `--instead TEXT`: what to do instead, in one sentence. It is shown when the action is stopped.
  - `--block`: deny these actions from now on, without waiting for a breach: for when the person asks for a block. `--broken`: the rule was broken (again): count that on the entry and turn the block on. With either, say in `--block-why '…'` who asked and why (see below).

  With one of these and no `--path`, `--command`, `--task` or `--everywhere`, the entry applies where it can be broken.

Put every value in single quotes. For an apostrophe inside a value, write `'\''`, or reword.

`nsit` exits with 0 when the entry is saved. When it refuses, do what its message says:

- exit 3, a duplicate or a lookalike: use `update` or `supersede` on the entry it names. Only when the two really are different rules, repeat the command with `--distinct-from <id>`.
- exit 4, a secret: reword without the value (see below). Never work around this check.
- exit 2, something is missing or too long: fix it and run the command again.

## After something failed

When a command fails because of how this project works (the wrong tool, a missing step, the wrong folder, a setting) and you find what works, record it, even though nobody typed a rule. The next session must not start with the same failure:

```bash
nsit add --source failure --command 'npm test' \
         --rule 'Run the tests with pnpm test, never npm test.' \
         --why 'npm cannot resolve the workspace packages; the lockfile is pnpm'\''s.'
```

- `--command`: the first words of the command that failed, once for each command that failed on the way and not only the first (`--command 'pytest' --command 'make test'`), and of the one that works if the lesson is about that one. The entry is listed at the start of every session as being for those commands only, and comes up again when one of them runs: a command the rule speaks of and `--command` leaves out gets no reminder. `nsit` prints a note when the rule names a command in backticks that is not among them.
- `--rule`: what to do from the start, so that following it avoids the failure. Not what to do once it has failed again. Right: "Run make setup before make test." Wrong: "If make test fails, run make setup": that lets the next session fail first. When more than one thing failed on the way (`pytest` is not installed, then `make test` misses its database, then `make setup && make test` works), the rule is the whole working way from the start: "Run the tests with make setup, then make test; pytest is not installed here."
- `--why`: what was tried and why it fails without that.
- Record it when you know what works, not at the first error. A test that fails because of the code you are changing, a compile error, a typo in your own command: none of these says how the project works, so record nothing.

A command whose line hides its exit code (`make test 2>&1 | tail -20` ends with 0 whatever `make` did) counts as failed when its output shows it: the plugin reads the output for clear signs such as `make: *** [...] Error 1`, "command not found" or "No module named".

The plugin asks about this in two places: next to the result of a failed command that looks like such a failure, and once at the end of a turn in which a command failed and nothing was recorded, unless a file was edited and the command then worked (then the code was at fault). A command that failed, and worked after another step with no file edited, is the typical lesson: that other step, done first. "Nothing to record" is a fine answer to both; then just go on. The question at the end is firmer when the failure looked like the wrong tool or a missing step and another command worked afterwards: then the working way was found in this turn, and it is to be recorded unless the memory already has it.

## When a rule keeps getting broken

A rule that names what breaks it (`--breaks-command`, `--breaks-path`) is watched by the plugin:

1. The first time the action comes up in a session, the call is held back once with the rule. Do what the rule says instead.
2. If the action is done anyway, the plugin notes on the entry that the rule was broken (how often, which day) and turns its block on.
3. From then on the action is denied every time, in every session. The index marks the entry `BLOCKED`.

When the person says a rule was broken again ("you did it again", "I told you twice", "this is the third time"), count that and turn the block on yourself, straight away, and tell them in one line:

```bash
nsit update never-edit-generated-by-hand --broken --block-why 'Ada: edited by hand again, the third time.'
```

- An entry there is: `nsit update <id> --breaks-command '…' --broken` or `--breaks-path '…'`. If it already names what breaks it, `nsit update <id> --broken` is enough.
- No entry yet, also when the rule is only written in `CLAUDE.md`: make the entry together with its block, `nsit add --rule '…' --why '…' --breaks-path '…' --instead '…' --broken --source 'CLAUDE.md'`.
- The person asks for a block and nothing was broken ("record it so that it cannot be done by habit"): `--block` in place of `--broken`. Nothing is counted then.
- `--block-why '…'`: who asked and why, in a few words. It is shown when the action is denied. `nsit` then shows the line in `CLAUDE.md` that says the same: remove it there, the entry says it now.
- Name the narrowest action that really is the breach. A block on `'git push*'` stops every push; `'git push * main'` stops the one that is forbidden. If no command or path stands for the breach (a style rule, for example), say so and record the correction without a block.

## A block is the person's to lift

When a call is denied because of a block, do what the entry says instead. Do not try another way to the same result: not another command, not a script, not editing the entry's file. If the blocked action is really needed, tell the person what is blocked and why, and ask.

Only when the person's message asks for it:

- `nsit allow <id> --why '…'`: lets the entry's action through for the rest of this turn; the block stays on.
- `nsit unblock <id> --why '…'`: lifts the block. The rule still holds; its action is held back once per session again, as a reminder. `nsit update <id> --block` turns the block on again.

When the person's own message asks for an action that a rule without a block forbids ("run npm run seed anyway, I have a backup"), the call is held back once as a reminder and nothing is counted: send it again, and say in your answer that it went against the rule.
- `nsit update`, `supersede` or `retire` on a blocked entry, when the person changes or ends the rule itself. `nsit update <id> --no-breaks` keeps the rule and stops watching for the action.

In `--why`, say who asked. These commands go through only in a turn in which the person's message asks for them; in any other turn they are denied. The message counts when it names the rule or speaks of a block, when it answers your question about a call that was stopped, or when it gives a plain permission ("I allow it this once", "you may", "go ahead and …") and the rule has already come up in this session. A note next to the message tells you which entries it opens.

## When an entry has ended or gone stale

The index at the start of the session, or a note next to a message, tells you when one of these happens:

- **The plugin ended an entry**, because its day has passed or its condition is met. It no longer applies. Tell the person in one line. The file stays, with `status: expired`, the day and the reason. If the rule should still hold, add it again with a new end.
- **A message reads as if a condition in words has happened** ("the redesign is merged"). The note names the entry. Check that it is so: look at the code or at git, or ask. If it is, `nsit retire <id> --why '…'` and tell the person. If not, leave the entry.
- **An entry is marked stale**: its paths match no file any more. Where git shows a rename, the new place is named. If the rule still holds for the files in their new place, give the entry its new paths, for example `nsit update <id> --path 'src/http/**'`, and when the rule's own words name the old place, give it new words in the same command (`--rule '…'`); `nsit` says so when they still do. The scope you pass replaces the old one, so repeat every `--path`, `--command` and `--task` that should stay. If the rule has no place any more, `nsit retire <id> --why '…'`. Tell the person which you did.
- **Scoped entries have not come up for a month.** The plugin counts how often an entry is given at a moment it applies. One that never is may no longer matter. `nsit tidy` lists these with the count and the last day. They are candidates only: propose to the person which to retire, and retire none on your own.
- **`CLAUDE.md` names paths that are gone.** Put the path right in `CLAUDE.md` with the Edit tool (the new place, where one is named), or remove the line if it has no place any more, and tell the person in one line.

## Never a secret

Never put a secret value in an entry: no key, token, password, connection string, or value from an `.env` file. Say where the value lives instead: "the Stripe key is STRIPE_SECRET_KEY in .env". This holds for a command you quote in a lesson too: when the command that worked carried a password or a token as an argument, write the variable or a placeholder in its place (`mysql -u root -p"$DB_PASSWORD" shop`, `curl -u "$API_USER:$API_PASS" …`, `--token <token>`).

## After writing

Tell the person in one line what you kept and where, for example: "Kept in the project memory: run the tests with pnpm, not npm (`.never-say-it-twice/entries/run-tests-pnpm-test-never-npm.md`)."

## CLAUDE.md and the memory: each thing once

The project's instructions are in two places: this memory, and the instruction files Claude Code loads by itself (`CLAUDE.md`, `.claude/CLAUDE.md`, `CLAUDE.local.md`, `CLAUDE.md` in subfolders). When your turn ends they must not say two different things, or the same thing twice.

After `nsit add`, `update`, `supersede` or `retire`, `nsit` prints the lines of those files that are on the entry's subject, with file and line number. It finds them by their words and cannot judge them, so read each one:

- The entry replaces or contradicts the line (the file says "Use npm for all installs", the person says "we moved to pnpm"): the line is outdated. Remove it with the Edit tool, or cut it down to what still holds.
- The line says the same as the entry: remove the line. The entry says it now, with its reason.
- The line is about something else: leave it.

Tell the person in one line what you changed, and in which file. The plugin itself never writes to these files; you do, like any other edit.

- `nsit` does not find every such line. If you know of one that the new entry replaces or contradicts, treat it the same way, listed or not.
- When `nsit add` answers that an instruction file already says this (exit 3), there is nothing to keep: that file is read at the start of every session. Add the entry only when it carries something the line does not: the reason, an end, where it applies, what breaks it.
- Don't copy entries into `CLAUDE.md`, and don't add a line there that an entry already says.
- The index at the start of a session lists, under "Needs attention", lines that repeat an entry or still say what an ended entry said, lines that are there twice, and a file that has outgrown 200 lines. Deal with them when you work in that file anyway, or when the person asks.
- When the person asks to clean up or tidy the instructions, run `nsit tidy`. It lists all of this, and how much room the memory takes at the start of a session, and changes nothing. Then make the edits (the files with the Edit tool, the entries with `nsit`) and tell the person what you changed.

## By hand, when `nsit` cannot run

`nsit` needs Python 3.8 or newer (`python3`, or `python` when that is one). If it says none was found, keep the memory by hand until it is installed:

1. Read the files in `.never-say-it-twice/entries/` first. If an entry is about the same subject, edit that file instead of adding one.
2. For a new entry, write `.never-say-it-twice/entries/<id>.md`, where `<id>` is a few lower-case words joined by dashes, in exactly this form:

```markdown
---
id: run-tests-with-pnpm
status: active
rule: "Run the tests with pnpm test, never npm test."
why: "The lockfile is pnpm's and npm rewrites it."
who: "Ada Example"
when: 2026-12-06
applies: scoped
commands: ["npm test"]
until: ""
source: "chat"
---
```

3. `applies` is `scoped` with one or more of `paths`, `commands` and `tasks` (each a list like `["a", "b"]`), or `everywhere` with none of them. `until` is words, or a day alone, like `"2026-12-20"`.
4. Leave the lines `breaks_commands`, `breaks_paths`, `block`, `block_since`, `block_why`, `broken` and `broken_last` as they are: they say which action breaks the rule and whether it is blocked.
5. To end an entry, set `status: retired` and add `ended: <date>` and `ended_why: "<reason>"`. To replace one, write the new file with `supersedes: <old id>`, and in the old file set `status: superseded`, `superseded_by: <new id>` and `ended: <date>`.
6. The rule about secrets holds here too, and nothing checks it for you.
