---
name: remember
description: Record a decision, rule, habit or lesson of this project in its memory, so that later sessions know it without being told again. Use when the person agrees or decides something (even in passing), says "always", "never", "from now on" or "leave X alone until Y", explains why something is done a certain way, corrects how you work, or when something failed and you found out how the project really works. Also use to change, replace or end an entry that is outdated, contradicted, or whose condition has been met.
---

# Keeping the project memory

This project has a memory: one small markdown file per entry in `.never-say-it-twice/entries/`. The active entries are shown to Claude at the start of every session, so something said once does not have to be said again.

You write the memory with one command, `nsit`. It checks each entry, refuses duplicates and secrets, and writes the file. While `nsit` works, don't create or edit entry files yourself.

Run every `nsit` command on its own: one command per Bash call, with nothing chained before or after it (no `&&`, `||`, `;`, pipes or redirections) and nothing for the shell to fill in (no `$VARIABLE`, `$(…)` or backticks: write the text itself, in single quotes). Run like this, `nsit` needs no permission prompt; in any other form the call is asked about, or refused where nobody is there to answer. Only if the shell answers that `nsit` is not found, run the same command again by its full path, `"${CLAUDE_PLUGIN_ROOT}/bin/nsit"`.

## What is worth an entry

Keep what a later session would otherwise get wrong:

- a decision or agreement, with its reason
- a rule or habit of this project ("we always…", "never…")
- a temporary restriction ("leave that page alone until the redesign is merged")
- a correction to how you worked
- how the project really works, learned from something that failed

Leave out what only matters for the task in hand, what the code or `CLAUDE.md` already says, and your own guesses. Record it when it is said; don't wait for the end of the session.

## First look for an entry on the same subject

The start of the session listed the active entries, and `nsit list` shows them again. If one is about the same thing, change it instead of adding another:

| Situation | Command |
|---|---|
| The same rule, with better wording, another reason or another scope | `nsit update <id> …` |
| The rule changed, and the new one replaces the old | `nsit supersede <id> --rule '…' --why '…'` |
| It no longer applies, or its "until" has happened | `nsit retire <id> --why '…'` |

Never leave two active entries that contradict each other.

## Adding an entry

```bash
nsit add --rule 'Run the tests with pnpm test, never npm test.' \
         --why 'The lockfile is pnpm'\''s and npm rewrites it.' \
         --command 'npm test'
```

```bash
nsit add --rule 'Leave the pricing page alone.' \
         --why 'The redesign will replace it.' --who 'Anna, design' \
         --path 'src/pages/pricing/**' --until 'the redesign branch is merged'
```

- `--rule`: the instruction in one sentence, worded as you would want to be told it next session. At most 200 characters.
- `--why`: the reason, in the person's words where you can. If they gave none and the conversation does not show one, write `not stated`; don't invent a reason. At most 300 characters.
- Where it applies. Pick the narrowest scope that is true; each of the first three can repeat.
  - `--path GLOB`: files or folders, counted from the top of the project, such as `'src/billing/**'`. A name without a slash, such as `'*.sql'` or `'migrations'`, matches at any depth.
  - `--command TEXT`: the first words of a shell command it is about, such as `'npm test'` or `'git push'`. `'npm test'` also covers `npm test --watch`, but not `npm run test`: give each form its own `--command`.
  - `--task WORD`: a kind of work, in the word the person would use when asking for it, such as `release` or `migration`
  - `--everywhere`: only when it holds for all work in the project

  A scoped entry is listed in one line at the start of every session, and given to you again the first time you read or change a matching file, run a matching command, or get a message with the task word. A matching command is held back once, so that you read the rule before it runs: run it again, changed if the rule asks for it.
- `--until TEXT`: when it stops applying, such as `'the redesign branch is merged'` or `'2026-12-20'`. Always give it for anything temporary, so a one-day remark does not become a permanent rule.
- `--when YYYY-MM-DD`: the day it was decided. Leave it out only when it is being decided now, in this conversation: it then defaults to today. When the person says it was decided earlier ("yesterday", "last week", "on Monday", "in the March planning"), work that day out from today's date and pass it; never let today's date stand for an earlier decision. For a vague time, pass the nearest day you can work out: seven days back for "last week", the first of the month for "in March".
- `--who NAME`: who decided or said it. When the person tells you it came from someone else ("Marta decided…", "the client wants…"), pass that name and role: `--who 'Marta, team lead'`. Leave it out only when the person you are talking to decided it themselves; it then defaults to the git user.
- `--source TEXT`: where it came from: `chat` (the default), `correction`, `failure`, or the file it was moved from.

Put every value in single quotes. For an apostrophe inside a value, write `'\''`, or reword.

`nsit` exits with 0 when the entry is saved. When it refuses, do what its message says:

- exit 3, a duplicate or a lookalike: use `update` or `supersede` on the entry it names. Only when the two really are different rules, repeat the command with `--distinct-from <id>`.
- exit 4, a secret: reword without the value (see below). Never work around this check.
- exit 2, something is missing or too long: fix it and run the command again.

## Never a secret

Never put a secret value in an entry: no key, token, password, connection string, or value from an `.env` file. Say where the value lives instead: "the Stripe key is STRIPE_SECRET_KEY in .env".

## After writing

Tell the person in one line what you kept and where, for example: "Kept in the project memory: run the tests with pnpm, not npm (`.never-say-it-twice/entries/run-tests-pnpm-test-never-npm.md`)."

## CLAUDE.md

The memory lives in the store, not in `CLAUDE.md`: don't copy entries there. If a line in `CLAUDE.md` is contradicted by what was just decided, propose the change to that line as a normal edit, for the person to accept, and keep the reason in an entry.

## By hand, when `nsit` cannot run

`nsit` needs python3 (3.8 or newer). If it says python3 was not found, keep the memory by hand until it is installed:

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

3. `applies` is `scoped` with one or more of `paths`, `commands` and `tasks` (each a list like `["a", "b"]`), or `everywhere` with none of them.
4. To end an entry, set `status: retired` and add `ended: <date>` and `ended_why: "<reason>"`. To replace one, write the new file with `supersedes: <old id>`, and in the old file set `status: superseded`, `superseded_by: <new id>` and `ended: <date>`.
5. The rule about secrets holds here too, and nothing checks it for you.
