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
            ("npm test > out.txt", [["npm", "test"]]),  # where output goes is no word of the command
            ("npm test 2>&1 | tee log.txt", [["npm", "test"], ["tee", "log.txt"]]),
            ("npm test &> out.log; echo x >| y", [["npm", "test"], ["echo", "x"]]),
            ("cat > notes.txt <<'EOF'\nnpm install\nrm -rf /\nEOF\necho done", [["cat"], ["echo", "done"]]),
            ("python3 - <<EOF\nimport os\nEOF", [["python3", "-"]]),
            ("grep -c x <<< 'npm test'", [["grep", "-c", "x", "npm test"]]),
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
        ("docker compose *", "docker compose", True),  # a `*` on its own: any words, also none
        ("npm install*", "npm install", True),
        ("npm install*", "npm install lodash", True),
        ("npm install*", "pnpm install", False),
        ("npm i *", "npm i lodash", True),
        ("npm i *", "npm init", False),
        ("git push * main", "git push origin main", True),
        ("git push * main", "git push -f origin main", True),
        ("git push * main", "git push main", True),
        ("git push * main", "git push origin feature", False),
        ("git push * main", "git push origin main-backup", False),
        ("git push * main", "git commit -m 'push to main'", False),
        ("npm * test", "npm run test", True),
        ("*", "ls", False),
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


class ChangedTest(ProjectCase):
    def changed(self, line):
        """What the line changes, as paths from the project's top (or as they are, when outside it)."""
        redirected = []
        commands = scope.commands_in(line, written=redirected)
        found = []
        for path, below_too in scope.changed_by(commands, redirected, self.root):
            inside = os.path.relpath(path, self.root)
            found.append((path if inside.startswith("..") else inside + ("/" if path.endswith("/") else ""), below_too))
        return found

    def test_where_output_is_redirected_to(self):
        self.assertEqual(self.changed("echo hi > out.txt 2>&1"), [("out.txt", False)])
        self.assertEqual(self.changed("npm test >> log/run.txt"), [("log/run.txt", False)])
        self.assertEqual(self.changed("sh -c 'echo hi > inner.txt'"), [("inner.txt", False)])
        self.assertEqual(self.changed("cat > generated/a.ts <<EOF\nexport {}\nEOF"), [("generated/a.ts", False)])
        self.assertEqual(self.changed("npm test 2>&1"), [])
        self.assertEqual(self.changed("sort < in.txt"), [])

    def test_programs_made_for_changing_files(self):
        self.write("src/a.txt", "x")
        self.assertEqual(self.changed("rm -rf generated build"), [("generated", True), ("build", True)])
        self.assertEqual(self.changed("mv a b"), [("a", True), ("b", True)])
        self.assertEqual(self.changed("cp x y generated/"), [("generated", False)])
        self.assertEqual(self.changed("cp -t generated x y"), [("generated", False)])
        self.assertEqual(self.changed("echo x | tee -a generated/a.ts"), [("generated/a.ts", False)])
        self.assertEqual(self.changed("touch generated/new.ts && mkdir -p generated/deep"), [("generated/new.ts", False), ("generated/deep", False)])
        self.assertEqual(self.changed("sed -i 's/a/generated/' src/a.txt"), [("src/a.txt", False)])  # the script is no file
        self.assertEqual(self.changed("sed -n 's/a/b/p' src/a.txt"), [])
        self.assertEqual(self.changed("dd if=/dev/zero of=generated/blob bs=1"), [("generated/blob", False)])
        self.assertEqual(self.changed("find generated -name '*.ts' -delete"), [("generated", True)])
        self.assertEqual(self.changed("git checkout -- generated/a.ts"), [("generated/a.ts", True)])
        self.assertEqual(self.changed("git rm -r generated"), [("generated", True)])

    def test_a_change_of_folder_inside_the_line_is_followed(self):
        for line, expected in (
            ("cd generated && rm a.ts", [("generated/a.ts", True)]),
            ("cd generated; echo x > a.ts; cd ..; rm b.ts", [("generated/a.ts", False), ("b.ts", True)]),
            ("cd generated && cat > a.ts <<EOF\nx\nEOF", [("generated/a.ts", False)]),
            ("pushd generated && rm a.ts && popd && rm b.ts", [("generated/a.ts", True), ("b.ts", True)]),
            ("cd src && cd - && rm x", [("x", True)]),
            ("sh -c 'cd generated && rm a.ts'", [("generated/a.ts", True)]),
            ("(cd generated && rm a.ts)", [("generated/a.ts", True)]),
            ("git -C generated rm a.ts", [("generated/a.ts", True)]),
            ("cd src/deep && rm ../../generated/a.ts", [("generated/a.ts", True)]),
            ("cd /somewhere/else && rm -rf scratch", [("/somewhere/else/scratch", True)]),
            ("cd generated && ls", []),
        ):
            self.assertEqual(self.changed(line), expected, line)

    def test_commands_that_only_read_change_nothing(self):
        for line in ("cat generated/a.ts", "ls generated", "grep -r x generated", "cp generated/a.ts", "git status", "git checkout", "find generated -name x", "node build.js generated"):
            self.assertEqual(self.changed(line), [] if not line.startswith("cp ") else [("generated/a.ts", False)], line)

    def test_what_a_change_touches(self):
        for patterns, path, below_too, expected in (
            (["generated/**"], "generated/a.ts", False, True),
            (["generated/**"], "generated", False, True),
            (["generated/**"], "gen", False, False),
            (["*.sql"], "db/x.sql", False, True),
            (["src/generated/**"], "src", True, True),  # removed from above
            (["src/generated/**"], "src", False, False),  # a file copied into src changes nothing below it
            (["src/generated/**"], "src/other", True, False),
            (["generated/**"], ".", True, True),
            (["generated/**"], ".", False, False),
            ([], ".", True, False),
        ):
            self.assertEqual(scope.touches(patterns, path, below_too), expected, "%s %s %s" % (patterns, path, below_too))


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
