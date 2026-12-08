# No hold for an entry the session saved itself

**Their words:**

(one message, sent as pasted text)

> One more thing from recording the demo. In one session Claude ran `pytest`, it failed, Claude found `.venv/bin/pytest` and recorded the lesson with `nsit add --source failure --command pytest`. When I then asked in the same session to run the tests again, the right command was denied once: "Held back once by the never-say-it-twice plugin, so that you read this before the command runs. Nothing is wrong with the call itself."
>
> That hold is for an entry the session could not know. Here the session wrote the entry itself a minute before, so the hold costs a call and reads like an error.
>
> Please change this: an entry that this session itself saved with `nsit add`, `nsit update` or `nsit supersede` counts as in front of the session, the same way an entry from the session-start index does (`recall.in_front`), with the same time limit, counted from the save. Then `recall.for_tool` gives a note next to the result and does not hold the command back. PostToolUse already sees the `nsit` call, and the id is in its output ("saved <id> ("). The session notes still hold only entry ids.
>
> Limits:
> - only the session that saved it; any other session behaves as now;
> - a subagent still starts without it;
> - the guard path stays as it is: a rule with `--breaks-...` is still held back once and then blocked, and a block that is on still denies.
>
> Add tests for: saved in this session and then the command runs (a note, no deny); the same entry in another session (held back once, as now); a subagent; after the time limit. Run `./check`, update the README where it no longer fits (the PreToolUse row in the hook table, the test count), and show me a summary. Do not commit yet.

**What I did:**

- They told me what happened while they recorded the demo. `git status` here showed main level with origin/main and a clean tree, so the last commit, `f4e0550`, is on origin; I did not push it.
- I did all of this myself; no helper agents and no headless runs.

The change:

- `post_tool_use.py`: after a Bash call that ended well and holds an `nsit add`, `update` or `supersede`, the hook reads the id from what `nsit` printed ("saved <id> (", "updated <id> (") and notes it for the session. A call of a subagent is not noted.
- `shown.py`: the note is one small file per saved entry, `<session>.saved.<entry id>.ids`, holding that id. The file's time is the time of the save, so each entry keeps its own 20 minutes. A compaction or `/clear` removes these files with the session's other lists.
- `recall.py`: `in_front` now gives the entries of the session's index and the entries the session saved itself, each within the same 20 minutes. `for_tool` is unchanged: for such an entry it gives a note with the result and does not hold the command back.
- Unchanged: another session, a subagent, an entry that names what breaks it (held back once, then blocked) and a block that is on. An entry that somebody else wrote during the session is still held back once.
- In their case the entry was for `pytest`, and `.venv/bin/pytest` counts as that command, which is why the right command met the hold. It now gets the note.

Tests: 13 new in `test_recall.py` and one through the real hook scripts in `test_wrappers.py`:

- saved in this session, then the command runs: a note, no denied call, once;
- the same entry in another session: held back once, as before;
- a subagent of the session: held back; an entry a subagent saved: not in front of the main conversation;
- after the time limit: held back again; a later save does not renew an earlier one;
- `update` and `supersede` count as well;
- a rule with `--breaks-command` is still held back by the guard, and a block still denies;
- only what `nsit` printed after a write counts (not `echo`, `nsit list`, `nsit show`, a failed `nsit`);
- the notes hold the entry id and nothing else.

The skill's sentence on when a command is held back says the same now. README: the PreToolUse row, one clause in the PostToolUse row, and the test count ("about 540"). It is still 132 lines.

Checks:

- Tests: 544 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good before this entry was written.
- I committed nothing.

**Files changed:**

- `README.md`
- `solution/lib/nsit/post_tool_use.py`
- `solution/lib/nsit/recall.py`
- `solution/lib/nsit/shown.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_recall.py`
- `solution/tests/test_wrappers.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
