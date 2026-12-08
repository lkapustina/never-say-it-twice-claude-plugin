import os
import time
import unittest

from helpers import ProjectCase, fake

from nsit import secretscan

# Made-up secrets, joined at run time: no file in this repo holds one in one piece.
GITHUB = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")
ANTHROPIC = fake("sk", "-ant-", "api03-", "Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2Ji1H")
STRIPE = fake("sk", "_live_", "51Hb2cD3eF4gH5iJ6kL7mN8o")
AWS = fake("AK", "IA", "IOSFODNN7EXAMPLE")
SLACK = fake("xo", "xb-", "123456789012-abcdefghijkl")
JWT = fake("ey", "JhbGciOiJIUzI1NiJ9", ".ey", "JzdWIiOiIxMjM0NTY3ODkwIn0", ".dBjftJeZ4CVPmB92K27uhbUJU1p1r")
DB_URL = fake("postgres", "://", "app", ":", "s3cr3tpw", "@", "db.internal/app")
PRIVATE_KEY = fake("-----BEGIN RSA ", "PRIVATE KEY", "-----")
BEARER = fake("Authorization: ", "Bearer ", "abcdefghijklmnop1234")
RANDOM = "q7Rt2Lm9Xc4Vb8Nz1Kp6Wd3Fg5Hj0"
HEX = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b"


class ShapesTest(unittest.TestCase):
    def test_known_kinds_of_secret_are_found(self):
        for secret in (GITHUB, ANTHROPIC, STRIPE, AWS, SLACK, JWT, DB_URL, PRIVATE_KEY, BEARER, RANDOM, HEX):
            found = secretscan.scan("Use %s for the deploy." % secret)
            self.assertTrue(found, secret[:6] + "... was not found")

    def test_a_finding_never_repeats_the_value(self):
        for secret in (GITHUB, STRIPE, DB_URL, RANDOM):
            for kind in secretscan.scan("the key is %s" % secret):
                self.assertNotIn(secret, kind)
                self.assertNotIn(secret[4:16], kind)

    def test_written_out_assignments_are_found(self):
        for text in (
            "set PASSWORD=hunter",
            "the admin password is hunter2!",
            'DB_PASSWORD: "tr0ub4dor"',
            "export API_KEY=abc123",
            "api key: 12ab34cd",
            "client_secret = Xy7pQ2",
            "AUTH_TOKEN=correcthorsebattery",
        ):
            self.assertTrue(secretscan.scan(text), text)

    # A password said in a sentence, with no digit or symbol in it to give it away.
    SAID = [
        ("The admin password is swordfish for the demo box.", "swordfish"),
        ("Demo login password: opensesame", "opensesame"),
        ("The password for the demo box is swordfish.", "swordfish"),
        ("The staging db password is now hunter.", "hunter"),
        ("The admin password is SWORDFISH.", "SWORDFISH"),
        ("The password was swordfish until last week.", "swordfish"),
        ("Log in with the password 'swordfish'.", "swordfish"),
        ("Use swordfish as the admin password on the demo box.", "swordfish"),
        ("Demo box credentials: admin/swordfish", "swordfish"),
        ("The credentials are admin / swordfish", "admin"),
        ("The passphrase is correct horse battery staple", "correct"),
        ("the token is opensesame", "opensesame"),
        ("The API key is letmein.", "letmein"),
        ("the secret key is swordfish", "swordfish"),
        ("pwd: swordfish", "swordfish"),
        ("AUTH_PASSWORD=hunter", "hunter"),
        ("PASSWORD=HUNTER", "HUNTER"),
        # Other ways of saying it.
        ("Set the admin password to swordfish on the demo box.", "swordfish"),
        ("The demo password should be swordfish.", "swordfish"),
        ("Use the password swordfish for the demo box.", "swordfish"),
        ("Log in as admin with password swordfish.", "swordfish"),
        ("The demo box pw is opensesame.", "opensesame"),
        ("Password (staging) - swordfish", "swordfish"),
        ("The staging login is admin:Tr0ub4dor.", "Tr0ub4dor"),
        ("The demo password must be opensesame for the workshop.", "opensesame"),
        ("The password has to be swordfish.", "swordfish"),
        ("Change the demo password back to swordfish after the workshop.", "swordfish"),
        ("The admin password defaults to swordfish.", "swordfish"),
        ("password \u2014 swordfish", "swordfish"),
        ("Basic auth admin:swordfish on staging.", "swordfish"),
        ("Credentials for the demo box are admin:swordfish.", "swordfish"),
        ("Log in with pw swordfish.", "swordfish"),
        ("The passcode will be opensesame.", "opensesame"),
        ("Rotate the deploy token to opensesame.", "opensesame"),
        ("Enter the passphrase swordfish when the script asks.", "swordfish"),
    ]

    def test_a_password_said_in_a_sentence_is_found(self):
        for text, value in self.SAID:
            found = secretscan.scan(text)
            self.assertTrue(found, text)
            for kind in found:
                self.assertNotIn(value, kind, text)


    AFTER_TOKEN = [
        ("Use token abc123def456 for the mailer sandbox.", "abc123def456"),
        ("The sandbox API key 9f8e7d6c5b4a works for tests.", "9f8e7d6c5b4a"),
        ("Sign requests with secret k3y5ecr3t in staging.", "k3y5ecr3t"),
        ("Log in with access token tok4821xyz.", "tok4821xyz"),
        ("Use key 482913 on the demo box.", "482913"),
    ]

    def test_a_value_with_digits_right_after_token_key_or_secret_is_found(self):
        for text, value in self.AFTER_TOKEN:
            found = secretscan.scan(text)
            self.assertTrue(found, text)
            for kind in found:
                self.assertNotIn(value, kind, text)
        self.assertEqual(secretscan.scan(self.AFTER_TOKEN[0][0]), ['the word right after "token", which reads as the secret itself'])

    def test_a_very_long_word_does_not_stall_the_scan(self):
        # An entry file may be up to 64 KB; the scan runs at every session start.
        for text in ("a" * 60000, "aB3-" * 15000, "a." * 30000, "password is the " * 3750):
            started = time.time()
            secretscan.scan(text)
            self.assertLess(time.time() - started, 2.0, text[:8])
        for text in ("set the password " * 3500, "login a:" * 7000, "password (" * 6000, "password swordfis " * 3500, "the token a1 " * 4500, "key " * 15000):
            started = time.time()
            secretscan.scan(text)
            self.assertLess(time.time() - started, 2.0, text[:8])


class NoFalseAlarmTest(unittest.TestCase):
    TEXTS = [
        "The admin token is ADMIN_TOKEN in .env.",
        "The db password is PGPASSWORD in the environment.",
        "The password is in the vault.",
        "The password for staging is in .env.staging.",
        "The db password is the one in 1Password.",
        "Never put the password in the repo because staging is public.",
        "The API key is per-environment; ask ops for yours.",
        "API key: ask Marta",
        "The token is short-lived and refreshed by the client.",
        "The token is opaque.",
        "The token is not logged anywhere.",
        "The deploy token is rotated every 90 days.",
        "The token for CI is DEPLOY_TOKEN.",
        "If the token is expired, call /auth/refresh.",
        "Passwords are hashed with argon2id.",
        "The secret is managed by Doppler.",
        "The secret is to keep PRs small.",
        "Secrets are in Vault: never in the repo.",
        "credentials: see the team vault",
        "The access key is scoped to the uploads bucket.",
        "Use the CI secret as the admin password.",
        "auth is cookie-based, no JWT in local storage.",
        "Token: JWT",
        "password: required",
        "password rules: at least 12 characters",
        "Run the tests with pnpm test, never npm test.",
        "The Stripe key is STRIPE_SECRET_KEY in .env; never paste its value.",
        "The token is read from process.env.API_TOKEN at start-up.",
        "Set API_KEY=<your key> in .env.local before running the seed script.",
        "The password is stored in 1Password under 'staging db'.",
        "password: ask Anna",
        "auth: handled by the gateway, not by this service",
        "Use Authorization: Bearer <token> on every request to the admin API.",
        "Leave src/pages/pricing/** alone until the redesign branch is merged.",
        "Money amounts are integer cents, e.g. 1999 for 19.99.",
        "Commit c0ffee1 broke the build; see docs/postmortems/2026-11-30-deploy.md.",
        "The API listens on http://localhost:3000/v1 in development.",
        "Snapshot tests live in src/components/__snapshots__/InvoiceTable.test.tsx.snap.",
        "Migrate to OAuth2 before the Q3 release; tracked as issue #4211.",
        "The session cookie is named sid and the token type is opaque.",
        "Ticket 550e8400-e29b-41d4-a716-446655440000 has the customer's report.",
        "id: migrate-to-oauth2-before-q3-release-and-drop-legacy-login",
        "Use NODE_OPTIONS=--max-old-space-size=4096 for the build.",
        "test_should_return_404_when_user_is_missing_from_the_tenant is flaky; retry once.",
        # Sentences about passwords, tokens and logins that hold none.
        "The password reset link expires after one hour.",
        "Password reset emails go through Postmark.",
        "Never log the password or the token.",
        "Hash the password with argon2id before saving it.",
        "The password field must have autocomplete=new-password.",
        "Reset the password to a temporary one and tell the user.",
        "Change the default password to something only ops knows.",
        "The password must be at least 12 characters long.",
        "The password should never be logged.",
        "A password manager is required for all shared logins.",
        "Set the session token TTL to 3600 seconds.",
        "Set the token to expire after one hour.",
        "Rotate the API key to a new one every quarter.",
        "Switch the password hashing to argon2id.",
        "Update the password to match the new policy.",
        "The staging login is on port 8443 at staging.example.com:8443.",
        "Log in at http://localhost:3000/admin.",
        "Credentials live in 1Password under staging:db.",
        "The account uses role arn:aws:iam::123456789012:role/deploy.",
        "Log in as admin with the password from 1Password.",
        "Passwords - never in the repo.",
        "The pw is in the vault.",
        "Password (staging) - see the vault.",
        "The demo password should be changed after the workshop.",
        "The admin password must be unique per environment.",
        "Never send the password to Slack.",
        "Do not write the token to disk.",
        "The password check lives in src/auth/verify.ts.",
        "The login page is src/pages/Login.tsx:42.",
        "The password typed by the user is never echoed.",
        "The password input has type=password and no placeholder.",
        "Users log in with email and password only.",
        "Never commit the password anywhere in the repo.",
        "The private key is ~/.ssh/deploy_ed25519.",
        "The password is bcrypt-hashed before it is stored.",
        "Set the admin password to the value of ADMIN_PASSWORD in .env.",
        "Use key F5 to refresh the preview.",
        "The cache key user42 is built from the user id.",
        "Use the primary key id2 when joining the tables.",
        "Sign tokens with key ed25519 and rotate every 90 days.",
        "Use key sha256 fingerprints to compare hosts.",
        "The token 401 response means the session expired.",
        "Each token 2048 bits long is generated by the vault.",
        "The API key v2 format is documented in docs/keys.md.",
        "The token expires after 3600 seconds.",
        "A secret 2026-12-06 rotation is planned.",
        "The key 1 and key 2 slots are both in use.",
        "The token type oauth2 is the only one we accept.",
        "Use token STRIPE_TOKEN_2 from the vault.",
    ]

    def test_ordinary_rules_pass(self):
        for text in self.TEXTS:
            self.assertEqual(secretscan.scan(text), [], text)


class EnvFileTest(unittest.TestCase):
    def test_parse_env(self):
        text = (
            "# comment\n"
            "PLAIN=value\n"
            "export EXPORTED=two words # trailing comment\n"
            'DOUBLE="quoted # not a comment"\n'
            "SINGLE='it is'\n"
            "EMPTY=\n"
            "  SPACED = padded  \n"
            "not a pair\n"
        )
        self.assertEqual(
            list(secretscan.parse_env(text)),
            [
                ("PLAIN", "value"),
                ("EXPORTED", "two words"),
                ("DOUBLE", "quoted # not a comment"),
                ("SINGLE", "it is"),
                ("EMPTY", ""),
                ("SPACED", "padded"),
            ],
        )


class ProjectSecretsTest(ProjectCase):
    def known(self, environ=None):
        return secretscan.project_secrets(self.root, environ or {})

    def test_values_of_env_files_are_known(self):
        self.write(".env", "ADMIN_PASSWORD=correct-horse\nSENTRY_DSN=https://abc@sentry.example/1\nPORT=3000\nNODE_ENV=production\n")
        self.write("backend/.env.local", "MAILGUN=mg-77zz88yy\n")
        self.write("deploy/prod.env", "REGION=eu-west-1\n")
        names = [(name, where) for name, _value, where in self.known()]
        self.assertEqual(
            names,
            [("ADMIN_PASSWORD", ".env"), ("SENTRY_DSN", ".env"), ("MAILGUN", "backend/.env.local"), ("REGION", "deploy/prod.env")],
        )

    def test_examples_and_dependencies_are_not_read(self):
        self.write(".env.example", "API_TOKEN=put-your-token-here\n")
        self.write("node_modules/pkg/.env", "API_TOKEN=abc123def456\n")
        self.write("a/b/c/d/.env", "API_TOKEN=too-deep-123456\n")
        self.assertEqual(self.known(), [])

    def test_harmless_values_are_not_guarded(self):
        self.write(
            ".env",
            "DEBUG=true\nHOST=localhost\nAPP_NAME=my-cool-app\nAUTH_PROVIDER=google\nTOKEN_TTL=3600\n"
            "KEY_FILE=/etc/app/key.pem\nAPI_URL=https://api.example.com/v1\nOTHER_TOKEN=${API_TOKEN}\n"
            "SORT_KEY=name\nCACHE_KEY_PREFIX=myapp\nAUTH_MODE=session\nKEYCLOAK_REALM=acme\nSSH_KEY=~/.ssh/id_deploy\n",
        )
        self.assertEqual(self.known(), [])

    def test_a_short_plain_value_under_a_secret_name_is_guarded(self):
        self.write(".env", "DB_PASSWORD=hunter\n")
        self.assertEqual([(name, where) for name, _value, where in self.known()], [("DB_PASSWORD", ".env")])
        found = secretscan.scan("Log in to the staging db with hunter.", self.known())
        self.assertEqual(found, ["the value of DB_PASSWORD from .env"])
        # A short plain word has to stand on its own to count.
        self.assertEqual(secretscan.scan("The hunters module is legacy; headhunter.py is next.", self.known()), [])

    def test_names_that_hold_the_secret_itself(self):
        self.write(
            ".env",
            "DB_PASS=swordfish\ndbPassword=opensesame\nPGPASSWORD=letmein\nDB_PASSWORD_PROD=hunter\nSTRIPE_KEY=abcd\n"
            "ADMIN_PASSWORD=1234\nSESSION_SECRET=/x7Yq\n",
        )
        self.write(".npmrc", "//registry.example.org/:_authToken=sesame\nsave-exact=true\n")
        names = [name for name, _value, _where in self.known()]
        self.assertEqual(
            names,
            ["DB_PASS", "dbPassword", "PGPASSWORD", "DB_PASSWORD_PROD", "STRIPE_KEY", "ADMIN_PASSWORD", "SESSION_SECRET", "//registry.example.org/:_authToken"],
        )

    def test_a_value_that_is_an_everyday_word_is_not_guarded(self):
        # Guarding these would refuse every rule that says "test", "admin" or "postgres".
        self.write(".env", "DB_PASSWORD=test\nPOSTGRES_PASSWORD=postgres\nADMIN_PASSWORD=admin\nJWT_SECRET=secret\nAPI_KEY=dev\n")
        self.assertEqual(self.known(), [])

    def test_a_known_value_is_found_whatever_it_looks_like(self):
        self.write(".env", "ADMIN_PASSWORD=correct-horse\n")
        found = secretscan.scan("Log in to the admin with correct-horse.", self.known())
        self.assertEqual(found, ["the value of ADMIN_PASSWORD from .env"])
        self.assertEqual(secretscan.scan("Log in with the admin password from .env.", self.known()), [])

    def test_secrets_of_the_environment_are_known(self):
        environ = {"DEPLOY_TOKEN": "plainlookingwords", "EDITOR": "vim-with-a-long-name", "SSH_AUTH_SOCK": "/run/user/1000/keyring/ssh"}
        self.assertEqual([(name, where) for name, _value, where in self.known(environ)], [("DEPLOY_TOKEN", "the environment")])

    def test_scan_all_names_each_kind_once(self):
        self.write(".env", "ADMIN_PASSWORD=correct-horse\n")
        found = secretscan.scan_all(["correct-horse", "again correct-horse", "clean"], self.known())
        self.assertEqual(found, ["the value of ADMIN_PASSWORD from .env"])

    def test_an_unreadable_folder_is_no_problem(self):
        self.assertEqual(secretscan.project_secrets(os.path.join(self.root, "missing"), {}), [])


# Made-up credentials as somebody types them on a command line, joined at run time like the ones above.
TYPED = fake("Tiger-", "Lily-42")
ISSUED = fake("Zx81kQw7", "Lm2Bn6")
PASSWORD = "the word %s, which reads as the password itself"
PAIR = 'the name:password pair after "%s" of %s, whose second half reads as the password itself'


class CommandLineTest(ProjectCase):
    """A credential given as an argument on a command line: where a lesson from a failed command would carry one."""

    REFUSED = (
        ("./export --user app --password " + TYPED, PASSWORD % 'right after "--password"'),
        ("npm publish --token " + ISSUED, 'the word right after "--token", which reads as the secret itself'),
        ("mysql -u root -p" + TYPED + " shop", PASSWORD % 'joined to "-p" of mysql'),
        ("docker login -u ci -p " + TYPED + " registry.example.com", PASSWORD % 'after "-p" of docker login'),
        ("sshpass -p '" + TYPED + "' ssh deploy@10.0.0.5", PASSWORD % 'after "-p" of sshpass'),
        ("redis-cli -a " + TYPED + " flushall", PASSWORD % 'after "-a" of redis-cli'),
        ("curl -u deploy:" + TYPED + " https://api.example.com/health", PAIR % ("-u", "curl")),
        ("Log in to the admin panel with admin / " + TYPED + ".", 'the name / password pair after "Log in", whose second half reads as the password itself'),
    )
    SAVED = (
        "mkdir -p build/out", "cp -p a b", "git log -p", "grep -a text file",
        "ssh -p 2222 deploy@10.0.0.5", "psql -U app -p 5433 shop", "docker run -p 8080:80 -u node api:dev",
        "pytest -p no:cacheprovider", "npm publish --tag next",
        "mysql -u root -p shop", "mysql -u root -p",
        'curl -u "$API_USER:$API_PASS" https://api.example.com/health', 'redis-cli -a "$REDIS_PASSWORD" ping',
        "Sign in with Google / GitHub on staging.", "Log in with your email / password.",
    )

    def test_every_line_that_must_be_refused(self):
        for text, kind in self.REFUSED:
            self.assertEqual(secretscan.scan(text), [kind], kind)
            self.assertEqual(secretscan.scan("It only works as `%s` here." % text.rstrip(".")), [kind], kind)  # as a rule would quote it
            for value in (TYPED, ISSUED, TYPED[:5], ISSUED[:6]):
                self.assertNotIn(value, kind)  # a finding names the place and never the value

    def test_every_line_that_must_still_be_saved(self):
        for text in self.SAVED:
            self.assertEqual(secretscan.scan(text), [], text)
            self.assertEqual(secretscan.scan("Run `%s` before the deploy." % text.rstrip(".")), [], text)

    def test_each_long_option_with_a_space_as_with_an_equals_sign(self):
        for option in ("--password", "--passwd", "--pass", "--token", "--secret", "--api-key", "--access-key", "--auth-token"):
            for text in ("tool %s %s" % (option, ISSUED), "tool %s '%s' --verbose" % (option, ISSUED), "tool %s=%s" % (option, ISSUED)):
                self.assertTrue(secretscan.scan(text), text.replace(ISSUED, "..."))
            for value in ("$DEPLOY_SECRET", '"$DEPLOY_SECRET"', "${DEPLOY_SECRET}", "<value>", "***", "xxxx", "--verbose"):
                self.assertEqual(secretscan.scan("tool %s %s" % (option, value)), [], option + " " + value)
        self.assertTrue(secretscan.scan("tool --db-password " + TYPED))  # a longer name that ends in the word

    def test_each_program_whose_short_option_takes_the_password(self):
        for text in (
            "mysql -u root -p%s shop", "mysqldump -u root -p%s shop > dump.sql", "mysqladmin -u root -p%s status", "mariadb -u root -p%s shop",
            "mysql -uroot -p'%s' shop", "docker login -u ci -p %s registry.example.com", "sshpass -p '%s' ssh deploy@10.0.0.5", "sshpass -p%s ssh deploy@10.0.0.5",
            "redis-cli -a %s flushall", "redis-cli -h cache -a %s ping",
        ):
            self.assertTrue(secretscan.scan(text % TYPED), text)
        for text in (
            "mysql -u root -p$DB_PASSWORD shop", 'mysql -u root -p"$DB_PASSWORD" shop', "mysql -u root -p<password> shop", "mysqldump -u root -p*** shop", "mariadb -pxxxx shop",
            "docker login -u ci -p $REGISTRY_PASSWORD registry.example.com", "docker login -u ci -p *** registry.example.com", "docker login -u ci --password-stdin registry.example.com",
            "sshpass -p <password> ssh deploy@10.0.0.5", 'sshpass -p "$SSH_PASS" ssh deploy@10.0.0.5', "sshpass -e ssh deploy@10.0.0.5",
            "redis-cli -a xxxx ping", "redis-cli -a $REDIS_PASSWORD --no-auth-warning ping",
            "mysql -h db -P 3306 -u app -p app_db", "mysql -p prompts for the password.", "docker login -p is deprecated; use --password-stdin.",
        ):
            self.assertEqual(secretscan.scan(text), [], text)

    def test_a_name_and_a_password_after_the_user_option(self):
        for text in (
            "curl -u deploy:%s https://api.example.com/health", "curl --user deploy:%s https://api.example.com", "curl -udeploy:%s https://api.example.com",
            "wget --user deploy:%s https://example.com/file", "wget --user=deploy:%s https://example.com/file", "http -u deploy:%s example.com", "http -a deploy:%s GET example.com",
        ):
            self.assertTrue(secretscan.scan(text % TYPED), text)
        for text in (
            'curl -u "$API_USER:$API_PASS" https://api.example.com/health', "curl -u ${API_USER}:${API_PASS} https://api.example.com", "curl -u deploy:<password> https://api.example.com",
            "curl -u deploy:*** https://api.example.com", "curl -u deploy:xxxx https://api.example.com", "curl -u deploy https://api.example.com:8443/health",
            "curl --user-agent 'Mozilla: 5.0' https://example.com", "curl -H 'Accept: application/json' https://example.com:8443", "curl -a -T notes.txt ftp://files.example.com/notes.txt",
            "git push -u origin feature:main", "docker run -u 1000:1000 api:dev",
        ):
            self.assertEqual(secretscan.scan(text), [], text)

    def test_a_login_pair_with_a_slash(self):
        for text in ("Log in to the admin panel with admin / %s.", "The staging credentials are admin / %s", "Use the account deploy / %s for the demo.", "Login: admin / %s"):
            self.assertTrue(secretscan.scan(text % TYPED), text)
        for text in (
            "Sign in with Google / GitHub on staging.", "Log in with your email / password.", "The account page has login / logout links.", "Accounts are free / pro.",
            "Log in on staging / production.", "Login attempts are capped at 5 / 15min per IP.", "Credentials rotate every 30 / 90 days.",
            "Log in with admin / <password>.", "Log in with admin / $ADMIN_PASSWORD.", "Log in with admin / ***.",
        ):
            self.assertEqual(secretscan.scan(text), [], text)

    def test_words_about_an_option_are_no_value(self):
        for text in (
            "Do not pass --password flag on the command line.", "The --token option reads NPM_TOKEN.", "Use --password and --user together.", "gh auth login --with-token < token.txt",
            "pg_dump --no-password shop", "ansible-playbook site.yml --ask-vault-pass -i inventory", "tool --token ./secrets/token.txt",
        ):
            self.assertEqual(secretscan.scan(text), [], text)

    def test_nsit_refuses_such_a_lesson_and_saves_the_others(self):
        for index, (text, kind) in enumerate(self.REFUSED):
            rule = "Run `%s`." % text if not text.startswith("Log in") else text
            code, out, err = self.nsit("add", "--id", "refused-%d" % index, "--source", "failure", "--everywhere", "--rule", rule, "--why", "The plain command fails here.")
            self.assertEqual((code, out), (4, ""), kind)
            self.assertIn(kind, err)
            self.assertNotIn(TYPED, err)
            self.assertNotIn(ISSUED, err)
        self.assertEqual(self.files(), [])
        for index, text in enumerate(self.SAVED):
            rule = "Run `%s`." % text if text[:1].islower() or text.startswith("./") else text
            code, _out, err = self.nsit("add", "--id", "saved-%d" % index, "--source", "failure", "--everywhere", "--rule", rule, "--why", "The plain command fails here.")
            self.assertEqual((code, err), (0, ""), text)
            os.remove(self.store.path("saved-%d" % index))


if __name__ == "__main__":
    unittest.main()
