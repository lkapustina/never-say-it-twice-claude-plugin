# Credentials typed as command-line arguments

**Their words:**

(one message, sent as pasted text)

> One more check before hand-in. I tried the secret check with credentials written as command-line arguments, where the value is not in any .env file. These were saved:
>
> - `./export --user app --password [removed]` and `npm publish --token [removed]` (the value after a space; with `=` it is refused already)
> - `mysql -u root -p[removed] shop`
> - `docker login -u ci -p [removed] registry.example.com`
> - `sshpass -p '[removed]' ssh deploy@10.0.0.5`
> - `redis-cli -a [removed] flushall`
> - `curl -u deploy:[removed] https://api.example.com/health`
> - "Log in to the admin panel with admin / [removed]."
>
> A lesson from a failed command is where such a line would come from: the command that worked is written into the entry as it was typed.
>
> Please make `secretscan` refuse these too:
> - `--password`, `--passwd`, `--pass`, `--token`, `--secret`, `--api-key`, `--access-key`, `--auth-token` followed by a space and a value (as with `=` today);
> - `-p<value>` of mysql, mysqldump, mysqladmin and mariadb; `-p <value>` of `docker login` and `sshpass`; `-a <value>` of `redis-cli`;
> - `-u` or `--user` with `<name>:<value>` of curl, wget and http;
> - a login pair written as `<name> / <value>` right after words like "log in", "login", "credentials", "account" (today only `name:value` is seen).
>
> The same limits as for the other shapes: a placeholder or a variable is not a secret (`$DB_PASSWORD`, `"$API_USER:$API_PASS"`, `<password>`, `***`, `xxxx`). And these must still be saved:
> - `mkdir -p build/out`, `cp -p a b`, `git log -p`, `grep -a text file`
> - `ssh -p 2222 deploy@10.0.0.5`, `psql -U app -p 5433 shop`, `docker run -p 8080:80 -u node api:dev`
> - `pytest -p no:cacheprovider`, `npm publish --tag next`
> - `mysql -u root -p shop` (`-p` alone, or followed by a space, asks for the password and holds none)
> - `curl -u "$API_USER:$API_PASS" https://api.example.com/health`, `redis-cli -a "$REDIS_PASSWORD" ping`
> - "Sign in with Google / GitHub on staging." and "Log in with your email / password."
>
> Add tests for every line of both lists. Run `./check`, update the README where a sentence no longer fits (the Limits line on the secret check, the test count), and show me a summary. Do not commit yet.

**What I did:**

- In their words above I put `[removed]` in place of the two example values they typed as a password and a token. Everything else is as they wrote it.
- `git status` here showed main level with origin/main and a clean tree, so the last commit, `958fdd9`, is on origin; I did not push it.
- I did all of this myself; no helper agents and no headless runs.
- First I ran both of their lists through the check as it stood: all eight lines of the first list were let through, and every line of the second was saved.

The change (`secretscan.py`):

- A long option followed by a space and a value: their eight names, and a longer name that ends in one of them (`--db-password`). The value counts by the same measure as after `=`. Not a value: another option, a placeholder or a variable, a path, and a word of the sentence ("--password flag", "the --token option").
- `--pass=...` with an equals sign was let through before as well; it is refused now.
- `-p` with the value joined to it, for mysql, mysqldump, mysqladmin, mariadb and their sister tools. `-p` alone or with a space after it is left alone.
- `-p` and a value for `docker login`, `sshpass` and, beyond their list, `podman login` and the mongo tools; `-a` and a value for `redis-cli`.
- `-u`, `-U`, `--user` or `--proxy-user` with `name:value` for curl, wget and http; beyond their list, `-a` and `--auth` for http, where httpie takes the pair.
- A login pair `name / value` after "log in", "login", "sign in", "credentials", "account": only when the second half has a digit or a sign like `!` or `&` in it, so that "Google / GitHub" and "email / password" stay.
- A finding names the place ('the word joined to "-p" of mysql') and never the value.

The skill says to write the variable or a placeholder in place of such a value when a lesson quotes a command. README: the Limits line on the secret check names these shapes, and the test count is "about 550". It is still 132 lines.

Tests: 8 new in `test_secretscan.py`:

- every line of the first list is refused, alone and quoted in a sentence, and through `nsit add` (exit code 4, nothing written);
- every line of the second list is saved, alone, quoted, and through `nsit add`;
- each of the eight long options with a space and with `=`, and with each placeholder;
- each program's short option, with placeholders and with the look-alikes;
- the name and password pair after the user option, with look-alikes (`git push -u origin feature:main`, `docker run -u 1000:1000`);
- the pair with a slash, with look-alikes ("login / logout", "5 / 15min");
- words about an option that are no value.
- The values in the tests are joined at run time, as the other made-up secrets there are.

Checks:

- Tests: 552 pass on Python 3.12. `claude plugin validate solution` passes with the same warnings. `./check`: all good before this entry was written.
- I committed nothing.

What it does not cover, which I told them: a password of fewer than four characters after `-p` or `-a` with a space; a short option of a program that is not in the list (`ldapsearch -w`, `smbclient -U user%pass`); a slash pair whose second half is a plain word ("admin / swordfish"); and it now refuses the manual-style `curl -u user:password`, which costs a reword.

**Files changed:**

- `README.md`
- `solution/lib/nsit/secretscan.py`
- `solution/skills/remember/SKILL.md`
- `solution/tests/test_secretscan.py`

**Where it stands:** done and not committed, as they asked. Waiting for them to look at the changes.
