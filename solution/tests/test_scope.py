"""Where an entry applies: the matching of paths, commands and task words."""
import os
import unittest

from helpers import ProjectCase

from nsit import scope


class PathTest(unittest.TestCase):
    CASES = (
        # A folder, with or without /**, is that folder and everything below it, from the project's top.
        ("src/api/**", "src/api/users.ts", True),
        ("src/api/**", "src/api/v2/users.ts", True),
        ("src/api/**", "src/api", True),
        ("src/api", "src/api/v2/users.ts", True),
        ("src/api/**", "src/apiv2/users.ts", False),
        ("src/api/**", "web/src/api/users.ts", False),
        ("src/pages/pricing/**", "src/pages/pricing.tsx", False),
        ("./web/**", "web/a.ts", True),
        ("/docs", "docs/x.md", True),
        ("/docs", "a/docs/x.md", False),
        # A name without a slash matches at any depth, as in .gitignore.
        ("*.sql", "db/migrations/001.sql", True),
        ("*.sql", "db/001.sqlx", False),
        ("migrations", "db/migrations/001.sql", True),
        ("migrations/", "migrations/001.sql", True),
        ("package.json", "web/package.json", True),
        # Wildcards.
        ("src/**/*.test.ts", "src/a/b/c.test.ts", True),
        ("src/**/*.test.ts", "src/c.test.ts", True),
        ("src/**/*.test.ts", "src/c.ts", False),
        ("web/*.ts", "web/a.ts", True),
        ("web/*.ts", "web/a/b.ts", False),
        ("src/a?.ts", "src/ab.ts", True),
        ("src/[ab]*.py", "src/a1.py", True),
        ("src/[!ab]*.py", "src/a1.py", False),
        ("src/[!ab]*.py", "src/c1.py", True),
        ("src/[x.ts", "src/[x.ts", True),
        ("**", "anything/at/all", True),
        ("", "x", False),
        ("src/api/**", "src/api/*.ts", True),  # a glob Claude searches with
    )

    def test_paths(self):
        for pattern, path, expected in self.CASES:
            self.assertEqual(scope.path_matches([pattern], path), expected, "%s on %s" % (pattern, path))

    def test_any_of_several_patterns(self):
        self.assertTrue(scope.path_matches(["docs/**", "src/api/**"], "src/api/users.ts"))
        self.assertFalse(scope.path_matches([], "src/api/users.ts"))

    def test_the_folders_a_search_glob_names(self):
        self.assertEqual(scope.static_prefix("src/api/**/*.ts"), "src/api")
        self.assertEqual(scope.static_prefix("**/*.ts"), "")
        self.assertEqual(scope.static_prefix("src/api/users.ts"), "src/api/users.ts")


class RelativeTest(ProjectCase):
    def test_a_path_as_seen_from_the_projects_top(self):
        inside = os.path.join(self.root, "src", "api", "users.ts")
        self.assertEqual(scope.relative(inside, self.root), "src/api/users.ts")
        self.assertEqual(scope.relative("api/users.ts", self.root, os.path.join(self.root, "src")), "src/api/users.ts")
        self.assertEqual(scope.relative(os.path.join(self.root, "src", "..", "docs", "a.md"), self.root), "docs/a.md")

    def test_outside_the_project_is_none(self):
        self.assertIsNone(scope.relative(os.path.dirname(self.root), self.root))
        self.assertIsNone(scope.relative(self.root, self.root))
        self.assertIsNone(scope.relative("/etc/hosts", self.root))
        self.assertIsNone(scope.relative("../elsewhere/x", self.root, self.root))

    def test_a_link_to_the_project_counts_as_the_project(self):
        link = self.root + "-link"
        os.symlink(self.root, link)
        self.addCleanup(os.unlink, link)
        self.assertEqual(scope.relative(os.path.join(link, "src", "a.ts"), self.root), "src/a.ts")


class CommandTest(unittest.TestCase):
    def test_a_line_is_read_command_by_command(self):
        for line, expected in (
            ("npm test", [["npm", "test"]]),
            ("cd web && npm test -- --watch", [["cd", "web"], ["npm", "test", "--", "--watch"]]),
            ("FOO=1 sudo -E npm install", [["npm", "install"]]),
            ("env NODE_ENV=test npm test", [["npm", "test"]]),
            ("sh -c 'npm test'", [["sh", "-c", "npm test"], ["npm", "test"]]),
            ('bash -lc "cd x; pnpm test"', [["bash", "-lc", "cd x; pnpm test"], ["cd", "x"], ["pnpm", "test"]]),
            ('git commit -m "fix npm test script"', [["git", "commit", "-m", "fix npm test script"]]),
            ("if npm test; then echo ok; fi", [["npm", "test"], ["echo", "ok"]]),
            ("x=$(npm test)", [["npm", "test"]]),
            ("/usr/bin/npm test # npm install", [["/usr/bin/npm", "test"]]),
            ("npm test > out.txt", [["npm", "test", "out.txt"]]),
            ("", []),
            ("'never closed", [["never closed"]]),
        ):
            self.assertEqual(scope.commands_in(line), expected, line)

    CASES = (
        ("npm test", "npm test", True),
        ("npm test", "npm test --watch", True),
        ("npm test", "cd web && npm test", True),
        ("npm test", "sh -c 'npm test'", True),
        ("npm test", "x=$(npm test)", True),
        ("npm test", "CI=1 npm test", True),
        ("npm test", "pnpm test", False),
        ("npm test", "npm run test", False),
        ("npm test", "echo npm test", False),
        ("npm test", "git commit -m 'npm test'", False),
        ("npm test", "", False),
        ("git push", "git push --force origin main", True),
        ("git push", "git pushx", False),
        ("npm", "/usr/local/bin/npm ci", True),
        ("rm -rf", "sudo rm -rf build", True),
        ("docker compose *", "docker compose up -d", True),
        ("docker compose *", "docker compose", False),
        ("", "ls", False),
    )

    def test_commands(self):
        for pattern, line, expected in self.CASES:
            self.assertEqual(scope.command_matches(pattern, scope.commands_in(line)), expected, "%s on %s" % (pattern, line))


class PathWordsTest(ProjectCase):
    def test_the_files_a_command_names(self):
        self.write("src/api/users.ts", "x")
        self.write("README.md", "x")
        words = lambda line, cwd=None: scope.path_words(scope.commands_in(line), self.root, cwd or self.root)  # noqa: E731
        self.assertEqual(words("cat src/api/users.ts"), ["src/api/users.ts"])
        self.assertEqual(words("ls src && wc -l README.md"), ["src", "README.md"])
        self.assertEqual(words("cd src/api && ls"), ["src/api"])
        self.assertEqual(words("prettier --write --config=.prettierrc.json 'src/api/*.ts'"), [".prettierrc.json", "src/api/*.ts"])
        self.assertEqual(words("cat users.ts", os.path.join(self.root, "src", "api")), ["src/api/users.ts"])
        self.assertEqual(words("npm test"), [])  # no file of that name here
        self.assertEqual(words("cat /etc/hosts ../outside.txt"), [])


class TaskTest(unittest.TestCase):
    CASES = (
        ("release", "Prepare the release notes", True),
        ("release", "We are releasing on Friday", True),
        ("release", "It was released yesterday", True),
        ("release", "a prerelease build", False),
        ("migration", "write the migrations for the new table", True),
        ("code review", "do a code-review of this branch", True),
        ("code review", "review the code", False),
        ("ship", "we are shipping it", True),
        ("dependency", "update the dependencies", True),
        ("deploy", "Deploying now", True),
        ("deploy", "redeploy it", False),
        ("ci", "fix the CI", True),
        ("ci", "draw a circle", False),
        ("", "anything", False),
    )

    def test_task_words(self):
        for task, message, expected in self.CASES:
            self.assertEqual(scope.task_matches([task], message), expected, "%s in %s" % (task, message))


if __name__ == "__main__":
    unittest.main()
