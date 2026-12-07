# They ran the tests

**Their words:**

They sent no words. They ran one command in the terminal, and its output came to me:

> python3 -m unittest discover -s solution/tests

It printed "Ran 316 tests in 9.851s" and "OK".

**What I did:**

- They ran the tests themselves: 316 pass, the same number as in my run.
- I changed nothing in the code. I looked at `git status` and the last commit: the slice is still uncommitted, as they asked.
- I told them the result matches mine and that nothing is committed.

**Files changed:** none besides this entry.

**Where it stands:** waiting for them. The slice (narrower reminder, token check, entries that end by themselves, stale paths) is built and not committed; they said "Don't commit yet".
