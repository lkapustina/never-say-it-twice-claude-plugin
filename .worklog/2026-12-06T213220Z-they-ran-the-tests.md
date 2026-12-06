# They ran the tests after the two fixes

**Their words:**

(no text; they ran one command in the session and its output came to me)

> python3 -m unittest discover -s solution/tests

**What I did:**

- They ran the test suite themselves. The output showed 150 tests, all OK, in 4.5 seconds. That is the same count I got when I ran it.
- I looked at `git status`: the working tree is as I left it after the two fixes, and the last commit is still the first slice.
- I changed no code and committed nothing.

**Files changed:** none

**Where it stands:** waiting for them. The two fixes (stricter secret check, the hook that approves nsit) and the work log entries since the first commit are not committed, as they asked. They say when.
