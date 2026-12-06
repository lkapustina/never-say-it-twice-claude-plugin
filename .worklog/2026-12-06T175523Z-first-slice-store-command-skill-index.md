# First slice: store, write command, remember skill, session-start index, sh wrapper

**Their words:**

(one message, sent as pasted text)

> Good list, I agree with the overall shape. Decisions before you build:
>
> 1. One store only. Plain markdown files inside the project, one entry per file, in a folder the plugin owns (not under .claude/, writes there prompt). Each entry says: the rule, why, who said it, when, where it applies (paths, commands, task words, or everywhere), until when, where it came from, and its status. No second copy in .claude/rules/: scoping is done by hooks from this one store, so nothing can drift or duplicate.
> 2. One write path. A single command in the plugin's bin/ creates, updates, supersedes and retires entries, refuses duplicates and scans for secrets. Claude calls it through the skill. A PreToolUse hook auto-approves it, only when the Bash call is exactly that command, so it never prompts. The plugin's own code makes no model calls and no network calls.
> 3. Python 3, standard library only, written for 3.8 or newer. Every hook starts through a small sh wrapper that checks python3 is there. If it is missing the session must still work: SessionStart prints the stored entries with plain shell and the skill tells Claude to keep entries by hand. The README lists python3 as a requirement.
> 4. The project's CLAUDE.md is never rewritten silently: Claude proposes a normal edit and the person accepts it. The plugin's own store is written without asking.
> 5. Scoring is automatic and we don't know how permission prompts get answered there, so prefer hook output and the plugin's own command over anything that prompts.
> 6. Plugin name stays never-say-it-twice. Set the owner name in marketplace.json from my git user name. Don't commit anything; I'll say when. When we commit, end every commit message with the standard Co-Authored-By: Claude trailer: this is built together with you and the history should say so. Commits and pushes go under my name.
>
> Now build the first slice only: the store format, the write command with tests (unittest), the remember skill, the SessionStart index, and the sh wrapper. Recheck exact hook field names against the docs before coding against them. When it's done, tell me how to try it with ./try-plugin on another project, and stop there.

**What I did:**

- Docs recheck. Four helper agents fetched Claude Code docs pages and quoted them to me: the skills page (frontmatter fields), the plugin components and create pages (`bin/` on the Bash tool's PATH, `hooks/hooks.json`), and the hooks reference. The first hooks fetch returned the SessionStart section only as a summary, so I sent a second agent that read it at fixed offsets and quoted it: the `source` and `cwd` input fields, plain stdout being added to Claude's context, the 10,000-character cap, `CLAUDE_ENV_FILE`, and that SessionStart takes command hooks only. I coded against those quotes.
- I set the owner name in `.claude-plugin/marketplace.json` from the git user name.
- I wrote the store format: one file per entry in `.never-say-it-twice/entries/<id>.md` inside the project, a block of `key: value` lines (id, status, rule, why, who, when, applies, paths, commands, tasks, until, source) plus optional notes. The folder name is my choice.
- I wrote the write command `nsit` (my choice of name) in `solution/bin/`: `add`, `update`, `supersede`, `retire`, `list`, `show`. It refuses duplicates and lookalikes, refuses secrets (known key shapes, `password=...` forms, long random strings, and the values in the project's own `.env` files, which it reads only to compare), and writes each file in one step.
- I wrote the SessionStart hook: it prints the active entries as plain text, everywhere-rules first, under 9,000 characters. Scoped entries are listed too, each labelled with its scope, because the hooks that will bring them up only in their place are not built yet. It also passes the project folder on to later `nsit` calls through `CLAUDE_ENV_FILE`.
- I wrote the sh wrappers (`solution/hooks/run.sh`, `solution/bin/nsit`, shared `solution/lib/find-python.sh`). Without python3 3.8+, session start prints the stored entries with plain shell and `nsit` exits with a message that points to the "By hand" part of the skill.
- I wrote the `remember` skill and 126 unittest tests. All tests pass on Python 3.12, the only Python on this machine; one test parses the code as Python 3.8 syntax, but nothing ran on a real 3.8.
- I ran `claude plugin validate solution`: passed, with warnings about no license, no icon and no author. I ran `./check`: one FAIL (README is still the challenge brief), one WARN (work log not committed), the rest PASS.
- I ran three headless Claude Code sessions in a throwaway project in my scratch folder, started with the same flags as `./try-plugin`, on their Claude account (one on Haiku, two on Sonnet). The hook output reached Claude, the skill loaded, `nsit` was on the PATH. A decision said in passing was stored with rule, why, who and when; a password said in passing was not stored; a changed decision superseded the old entry; a temporary rule got its path and its "until".
- Those runs showed two things, which I fixed in the skill text: Claude chained `nsit ... || <full path> ...` in one call, which was denied; and it left out `--who` when the person named someone else as the decider.
- I added a `.gitignore` for Python cache files.
- Not built, as it was not in this slice: the PreToolUse hook that auto-approves `nsit`. Until then the first `nsit` call in a session asks for permission.
- I committed nothing.

**Files changed:**

- `.claude-plugin/marketplace.json`
- `.gitignore`
- `solution/bin/nsit`
- `solution/hooks/hooks.json`
- `solution/hooks/run.sh`
- `solution/lib/find-python.sh`
- `solution/lib/nsit_main.py`
- `solution/lib/nsit/__init__.py`
- `solution/lib/nsit/store.py`
- `solution/lib/nsit/dedupe.py`
- `solution/lib/nsit/secretscan.py`
- `solution/lib/nsit/cli.py`
- `solution/lib/nsit/session_start.py`
- `solution/lib/nsit/hooks.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/helpers.py`
- `solution/tests/test_store.py`
- `solution/tests/test_dedupe.py`
- `solution/tests/test_secretscan.py`
- `solution/tests/test_cli.py`
- `solution/tests/test_session_start.py`
- `solution/tests/test_wrappers.py`
- `solution/tests/test_plugin_files.py`

**Where it stands:** the first slice is done and not committed. Waiting for them to try it with `./try-plugin` and say what comes next.
