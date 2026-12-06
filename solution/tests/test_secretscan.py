import os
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


class NoFalseAlarmTest(unittest.TestCase):
    TEXTS = [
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
            "KEY_FILE=/etc/app/key.pem\nAPI_URL=https://api.example.com/v1\nOTHER_TOKEN=${API_TOKEN}\n",
        )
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
