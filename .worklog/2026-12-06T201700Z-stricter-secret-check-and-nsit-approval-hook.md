# Stricter secret check, and the hook that approves nsit

**Their words:**

(one message, sent as pasted text)

> Pushed. Two fixes before the next slice:
>
> 1. The secret check lets these through. I tried them with nsit in a scratch folder:
>    - .env has DB_PASSWORD=hunter, and a rule that contains "hunter" is saved. A short lower-case value under a secret-like name is not guarded.
>    - "The admin password is swordfish for the demo box." is saved, because the value has no digit.
>    - "Demo login password: opensesame" is saved.
>    A wrong refusal only costs a reword; a stored secret costs the whole try. Make the check stricter for these, add them as tests, and keep "The admin token is ADMIN_TOKEN in .env." allowed.
> 2. Build the PreToolUse hook that auto-approves nsit, only when the Bash call is exactly one nsit command. You found that a call that would prompt is denied in headless mode, and scoring is automatic, so without it nothing gets stored there.
>
> Stop after that and tell me what changed. Don't commit the fixes yet.

**What I did:**

- They told me they pushed and that they had tried the three cases with nsit in a scratch folder. `git status` here showed main level with origin/main.
- Docs recheck. Two helper agents fetched the Claude Code docs and quoted them to me: the hooks reference (the PreToolUse input fields, the `hookSpecificOutput` answer with `permissionDecision`, `permissionDecisionReason` and `additionalContext`, the matcher rules, that stdout must hold only the JSON object) and the permissions and plugins pages (a hook's "allow" does not override deny or ask rules, and has no effect on a writing command in plan mode). I coded against those quotes.

Fix 1, the secret check (`solution/lib/nsit/secretscan.py`):

- A value in an `.env` file is now guarded whatever it looks like when its name says the value is the secret itself (`DB_PASSWORD`, `dbPassword`, `DB_PASSWORD_PROD`, `STRIPE_KEY`, `_authToken`). Names that end in a word like `_TTL`, `_FILE` or `_PROVIDER` are read as before.
- A short plain value is matched as a whole word, so "hunter" is found in a rule but not inside "hunters".
- I kept a short list of values that are not guarded even as passwords (test, admin, postgres, password and the like), because guarding them would refuse every rule that mentions the word. This is my choice.
- "the password is swordfish", "password: opensesame", "the password for the demo box is swordfish", "the password 'swordfish'" and "swordfish as the admin password" are now refused with no digit needed. The same goes for token, secret, API key and credentials. A word in capitals such as SWORDFISH no longer passes as a variable name.
- A list of ordinary words keeps sentences like "the password is stored in the vault" and "The admin token is ADMIN_TOKEN in .env." allowed. A sentence refused by mistake gets a message that names the place ("the word after \"password is\"") and never the value, plus a line saying to word it another way.
- While timing the scan I found one of my new patterns took over a minute on a 60,000-character word. I fixed it, and also an older pattern (addresses with a password) that took 5 seconds on the same input, and added a speed test.
- I added their three cases and the allowed sentence as tests, in the scan tests and through the command.

Fix 2, the hook (`solution/lib/nsit/approve.py`, wired in `solution/hooks/hooks.json`):

- A PreToolUse hook on Bash answers "allow" only when the command line is one `nsit` command: started as `nsit` or by the plugin's own full path, with nothing chained, piped or redirected to a file, no `$VARIABLE`, `$(...)` or backticks, and no unquoted pattern characters. A closing `2>&1` is accepted. This last allowance is my choice.
- It gives no "allow" when `--root` is used (another folder), or when another program called `nsit` comes first on the PATH the hook sees.
- When nsit is part of a longer command line, the hook adds a note for Claude saying to run it on its own. It does not decide anything in that case.
- With python3 missing the hook does nothing.
- Because nsit now runs without asking, I made `nsit show` and `--id` refuse anything that is not a plain id, so they cannot be pointed at other files.
- I added one sentence to the remember skill about running nsit on its own.
- Tests: the word splitting is compared with real sh, bash and dash; the hook is run through the sh wrapper with and without python3. All 150 tests pass on Python 3.12.

Checks:

- I ran two headless Claude Code sessions on their Claude account in a throwaway project in my scratch folder, with the same flags as `./try-plugin` and no tools allowed in advance. On Sonnet: a decision and a password said in passing; `nsit add` ran without a prompt, nothing was denied, the decision was stored and the password was not. On Haiku: `nsit list | head -5` was denied, Claude read the hook's note and ran `nsit list` alone, which went through.
- In the Sonnet run the person said the decision was made "yesterday" and the entry got today's date. The skill does not mention `--when`. I did not change that.
- I tried their three cases with the real command in a scratch folder: all refused with exit 4; the ADMIN_TOKEN sentence was saved.
- `claude plugin validate solution`: passed, same warnings as before. `./check`: one FAIL (README is still the challenge brief), one WARN (work log entries not committed).
- I updated my own notes outside the repo on how to run the headless check.
- I committed nothing.

**Files changed:**

- `solution/lib/nsit/secretscan.py`
- `solution/lib/nsit/approve.py` (new)
- `solution/lib/nsit/hooks.py`
- `solution/lib/nsit/cli.py`
- `solution/hooks/hooks.json`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_secretscan.py`
- `solution/tests/test_approve.py` (new)
- `solution/tests/test_cli.py`
- `solution/tests/test_wrappers.py`
- `solution/tests/test_plugin_files.py`

**Where it stands:** done and not committed. Waiting for them to look at the changes and say whether to commit.
