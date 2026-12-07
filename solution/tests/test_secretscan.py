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


if __name__ == "__main__":
    unittest.main()
