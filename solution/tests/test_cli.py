import os
import shutil
import subprocess
import unittest

from helpers import TODAY, WHY, ProjectCase, fake

from nsit.store import parse_entry

TOKEN = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")


class AddTest(ProjectCase):
    def test_an_entry_says_rule_why_who_when_where_until_source_and_status(self):
        code, out, err = self.nsit(
            "add",
            "--rule", "Leave the pricing page alone.",
            "--why", "The redesign will replace it.",
            "--who", "Anna (design)",
            "--path", "src/pages/pricing/**",
            "--command", "npm run build:pricing",
            "--task", "pricing",
            "--until", "the redesign branch is merged",
            "--source", "correction",
        )
        self.assertEqual((code, err), (0, ""))
        self.assertIn("saved leave-pricing-page-alone (.never-say-it-twice/entries/leave-pricing-page-alone.md)", out)
        self.assertEqual(
            self.read("leave-pricing-page-alone"),
            "---\n"
            "id: leave-pricing-page-alone\n"
            "status: active\n"
            'rule: "Leave the pricing page alone."\n'
            'why: "The redesign will replace it."\n'
            'who: "Anna (design)"\n'
            "when: %s\n"
            "applies: scoped\n"
            'paths: ["src/pages/pricing/**"]\n'
            'commands: ["npm run build:pricing"]\n'
            'tasks: ["pricing"]\n'
            'until: "the redesign branch is merged"\n'
            'source: "correction"\n'
            "---\n" % TODAY,
        )

    def test_defaults(self):
        entry_id = self.add("Use pnpm.")
        entry = self.store.get(entry_id)
        self.assertEqual((entry.who, entry.when, entry.source, entry.until, entry.scoped), ("tester", TODAY, "chat", "", False))

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_who_is_the_git_user_by_default(self):
        env = {"PATH": os.environ["PATH"], "HOME": self.root, "USER": "tester", "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run(["git", "init", "-q", self.root], check=True, env=env)
        subprocess.run(["git", "-C", self.root, "config", "user.name", "Ada Example"], check=True, env=env)
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", env=env)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.store.get("use-pnpm").who, "Ada Example")

    def test_it_must_say_where_it_applies(self):
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", WHY)
        self.assertEqual(code, 2)
        self.assertIn("say where it applies", err)
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", "--path", "src/**")
        self.assertEqual(code, 2)
        self.assertEqual(self.files(), [])

    def test_it_must_say_why(self):
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--everywhere")
        self.assertEqual(code, 2)
        self.assertIn("--why", err)
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", "   ", "--everywhere")
        self.assertEqual(code, 2)
        self.assertIn("'why' is empty", err)

    def test_text_is_kept_on_one_line(self):
        entry_id = self.add("Use pnpm,\n  not npm.", "--why", "Line one.\nLine two.")
        self.assertEqual(self.store.get(entry_id).rule, "Use pnpm, not npm.")
        self.assertEqual(self.read(entry_id).count("\n"), 11)  # two '---' lines and nine fields, no more

    def test_entries_stay_short(self):
        code, _out, err = self.nsit("add", "--rule", "word " * 60, "--why", WHY, "--everywhere")
        self.assertEqual(code, 2)
        self.assertIn("keep it to 200", err)
        self.assertEqual(self.files(), [])

    def test_a_chosen_id_must_be_free_and_well_formed(self):
        self.assertEqual(self.add("Use pnpm.", "--id", "pkg-manager"), "pkg-manager")
        code, _out, err = self.nsit("add", "--rule", "Lint before commit.", "--why", WHY, "--everywhere", "--id", "pkg-manager")
        self.assertEqual(code, 2)
        self.assertIn("already an entry", err)
        code, _out, _err = self.nsit("add", "--rule", "Lint before commit.", "--why", WHY, "--everywhere", "--id", "../escape")
        self.assertEqual(code, 2)
        self.assertEqual(self.files(), ["pkg-manager.md"])

    def test_an_id_is_never_a_path(self):
        # Another .md file of the project is not an entry: it is neither shown nor reported as taken.
        self.write("notes.md", "---\nrule: private notes\n---\n")
        outside = "../../notes"
        code, out, err = self.nsit("show", outside)
        self.assertEqual((code, out), (5, ""))
        self.assertNotIn("private", err)
        code, _out, err = self.nsit("add", "--rule", "Lint before commit.", "--why", WHY, "--everywhere", "--id", outside)
        self.assertEqual(code, 2)
        self.assertNotIn("already an entry", err)
        self.assertEqual(self.files(), [])

    def test_a_bad_date_is_refused(self):
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", "--when", "yesterday")
        self.assertEqual(code, 2)
        self.assertIn("--when must be a date", err)

    def test_related_entries_are_pointed_out(self):
        self.add("Deploys go out on Tuesdays only.")
        code, out, _err = self.nsit("add", "--rule", "Deploy on Thursdays.", "--why", WHY, "--task", "deploy")
        self.assertEqual(code, 0)
        self.assertIn("on the same subject", out)
        self.assertIn("deploys-go-out-tuesdays-only", out)


class DuplicateTest(ProjectCase):
    def test_the_same_rule_twice_is_refused(self):
        self.add("Use pnpm, not npm.")
        code, out, err = self.nsit("add", "--rule", "use PNPM not npm", "--why", "Another reason.", "--path", "src/**")
        self.assertEqual((code, out), (3, ""))
        self.assertIn("already has this rule", err)
        self.assertIn("nsit update use-pnpm-not-npm", err)
        self.assertNotIn("--distinct-from", err)
        self.assertEqual(self.files(), ["use-pnpm-not-npm.md"])

    def test_the_same_rule_cannot_be_declared_distinct(self):
        self.add("Use pnpm, not npm.")
        code, _out, _err = self.nsit("add", "--rule", "Use pnpm, not npm!", "--why", WHY, "--everywhere", "--distinct-from", "use-pnpm-not-npm")
        self.assertEqual(code, 3)

    def test_a_lookalike_is_refused_with_the_ways_out(self):
        self.add("Run the tests with pnpm test, never npm test.")
        code, _out, err = self.nsit("add", "--rule", "Run tests with npm test.", "--why", WHY, "--everywhere")
        self.assertEqual(code, 3)
        self.assertIn('run-tests-pnpm-test-never-npm: "Run the tests with pnpm test, never npm test." (everywhere)', err)
        self.assertIn("nsit supersede run-tests-pnpm-test-never-npm", err)
        self.assertIn("--distinct-from run-tests-pnpm-test-never-npm", err)
        self.assertEqual(len(self.files()), 1)

    def test_a_lookalike_can_be_declared_distinct(self):
        first = self.add("Use tabs for indentation in Makefiles.")
        code, _out, err = self.nsit(
            "add", "--rule", "Use spaces for indentation in Makefiles of the legacy folder.", "--why", WHY, "--path", "legacy/**", "--distinct-from", first
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(len(self.files()), 2)

    def test_distinct_from_must_name_an_entry(self):
        code, _out, err = self.nsit("add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", "--distinct-from", "no-such")
        self.assertEqual(code, 5)
        self.assertIn("no-such", err)

    def test_an_ended_entry_does_not_block_a_new_one(self):
        first = self.add("Use pnpm, not npm.")
        self.assertEqual(self.nsit("retire", first, "--why", "We moved to bun.")[0], 0)
        self.assertEqual(self.add("Use pnpm, not npm."), "use-pnpm-not-npm-2")


class SecretTest(ProjectCase):
    def refused(self, *argv):
        code, out, err = self.nsit(*argv)
        self.assertEqual((code, out), (4, ""))
        self.assertIn("never keeps secret values", err)
        return err

    def test_a_token_is_refused_in_any_part(self):
        for flag in ("--rule", "--why", "--until", "--source", "--who", "--path", "--command", "--task"):
            argv = ["add", "--rule", "Deploy with the CI token.", "--why", WHY, "--everywhere"]
            if flag in ("--path", "--command", "--task"):
                argv.remove("--everywhere")
            if flag in argv:
                argv[argv.index(flag) + 1] = "Deploy with %s." % TOKEN
            else:
                argv += [flag, "x %s" % TOKEN]
            err = self.refused(*argv)
            self.assertNotIn(TOKEN, err)
            self.assertIn("a GitHub token", err)
        self.assertEqual(self.files(), [])

    def test_a_value_from_the_projects_env_file_is_refused(self):
        self.write(".env", "ADMIN_PASSWORD=correct-horse\n")
        err = self.refused("add", "--rule", "Log in to the admin as root with correct-horse.", "--why", WHY, "--everywhere")
        self.assertIn("the value of ADMIN_PASSWORD from .env", err)
        self.assertNotIn("correct-horse", err)
        self.assertEqual(self.files(), [])
        self.assertEqual(self.add("Log in to the admin with ADMIN_PASSWORD from .env."), "log-admin-admin-password-from-env")

    def test_a_short_plain_password_from_the_env_file_is_refused(self):
        self.write(".env", "DB_PASSWORD=hunter\n")
        err = self.refused("add", "--rule", "Seed the local database as app with hunter.", "--why", WHY, "--everywhere")
        self.assertIn("the value of DB_PASSWORD from .env", err)
        self.assertNotIn("hunter", err)
        self.assertEqual(self.files(), [])

    def test_a_password_said_in_a_sentence_is_refused(self):
        for rule, value in (
            ("The admin password is swordfish for the demo box.", "swordfish"),
            ("Demo login password: opensesame", "opensesame"),
        ):
            err = self.refused("add", "--rule", rule, "--why", WHY, "--everywhere")
            self.assertNotIn(value, err)
            self.assertIn("reads as the password itself", err)
            self.assertIn("word that part another way", err)
        self.assertEqual(self.files(), [])

    def test_other_ways_of_saying_a_password_are_refused(self):
        for rule, value in (
            ("Set the admin password to swordfish on the demo box.", "swordfish"),
            ("The demo password should be swordfish.", "swordfish"),
            ("Use the password swordfish for the demo box.", "swordfish"),
            ("Log in as admin with password swordfish.", "swordfish"),
            ("The demo box pw is opensesame.", "opensesame"),
            ("Password (staging) - swordfish", "swordfish"),
            ("The staging login is admin:Tr0ub4dor.", "Tr0ub4dor"),
        ):
            err = self.refused("add", "--rule", rule, "--why", WHY, "--everywhere")
            self.assertNotIn(value, err, rule)
            self.assertIn("reads as the password itself", err, rule)
        self.assertEqual(self.files(), [])

    def test_saying_where_a_secret_lives_is_kept(self):
        self.assertEqual(self.add("The admin token is ADMIN_TOKEN in .env."), "admin-token-admin-token-env")

    def test_an_ordinary_sentence_about_passwords_is_kept(self):
        self.assertEqual(self.add("The password reset link expires after one hour."), "password-reset-link-expires-after-one")
        self.assertEqual(self.add("Reset the demo password to a temporary one after each workshop."), "reset-demo-password-temporary-one-after")

    def test_update_supersede_and_retire_refuse_secrets_too(self):
        first = self.add("Deploy with the CI token.")
        before = self.read(first)
        self.refused("update", first, "--why", "The token is %s" % TOKEN)
        self.refused("supersede", first, "--rule", "Deploy with %s" % TOKEN, "--why", WHY)
        self.refused("retire", first, "--why", "Replaced by %s" % TOKEN)
        self.assertEqual(self.read(first), before)
        self.assertEqual(self.files(), [first + ".md"])


class UpdateTest(ProjectCase):
    def test_update_changes_what_is_given_and_keeps_the_rest(self):
        first = self.add("Use pnpm.", "--path", "web/**", "--until", "we move to bun")
        code, out, err = self.nsit("update", first, "--why", "The lockfile is pnpm's.", "--command", "npm install", "--until", "", today="2026-12-08")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("updated use-pnpm", out)
        entry = self.store.get(first)
        self.assertEqual((entry.rule, entry.why, entry.when, entry.updated), ("Use pnpm.", "The lockfile is pnpm's.", TODAY, "2026-12-08"))
        self.assertEqual((entry.paths, entry.commands, entry.until), ([], ["npm install"], ""))

    def test_update_can_widen_to_everywhere(self):
        first = self.add("Use pnpm.", "--path", "web/**")
        self.assertEqual(self.nsit("update", first, "--everywhere")[0], 0)
        self.assertFalse(self.store.get(first).scoped)
        self.assertIn("applies: everywhere", self.read(first))

    def test_update_needs_something_to_change(self):
        first = self.add("Use pnpm.")
        code, _out, err = self.nsit("update", first)
        self.assertEqual(code, 2)
        self.assertIn("nothing to change", err)

    def test_update_of_a_missing_entry(self):
        code, _out, err = self.nsit("update", "no-such", "--why", "x")
        self.assertEqual(code, 5)
        self.assertIn("there is no entry 'no-such'", err)

    def test_update_cannot_turn_an_entry_into_a_copy_of_another(self):
        self.add("Use pnpm, not npm.")
        second = self.add("Lint before every commit.")
        code, _out, _err = self.nsit("update", second, "--rule", "Use pnpm not npm")
        self.assertEqual(code, 3)
        self.assertEqual(self.store.get(second).rule, "Lint before every commit.")

    def test_rewording_an_entry_is_not_a_duplicate_of_itself(self):
        first = self.add("Use pnpm, not npm.")
        self.assertEqual(self.nsit("update", first, "--rule", "Use pnpm, never npm.")[0], 0)


class SupersedeTest(ProjectCase):
    def test_the_new_entry_replaces_the_old_one(self):
        old = self.add("Deploys go out on Tuesdays.", "--task", "deploy", "--until", "the release train starts")
        code, out, err = self.nsit("supersede", old, "--rule", "Deploys go out on Thursdays.", "--why", "Tuesday clashes with the planning call.", today="2026-12-09")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("it replaces deploys-go-out-tuesdays, which is now marked superseded", out)
        new_entry = self.store.get("deploys-go-out-thursdays")
        old_entry = self.store.get(old)
        self.assertEqual((new_entry.status, new_entry.supersedes, new_entry.when), ("active", old, "2026-12-09"))
        self.assertEqual((new_entry.tasks, new_entry.until), (["deploy"], "the release train starts"))  # carried over
        self.assertEqual((old_entry.status, old_entry.superseded_by, old_entry.ended), ("superseded", "deploys-go-out-thursdays", "2026-12-09"))
        code, out, _err = self.nsit("list")
        self.assertEqual(out.count("\n"), 1)
        self.assertIn("Thursdays", out)

    def test_scope_and_end_can_be_given_anew(self):
        old = self.add("Deploys go out on Tuesdays.", "--task", "deploy", "--until", "the release train starts")
        self.assertEqual(self.nsit("supersede", old, "--rule", "Deploys go out on Thursdays.", "--why", WHY, "--everywhere", "--until", "")[0], 0)
        new_entry = self.store.get("deploys-go-out-thursdays")
        self.assertEqual((new_entry.scoped, new_entry.until), (False, ""))

    def test_the_same_rule_is_not_a_replacement(self):
        old = self.add("Deploys go out on Tuesdays.")
        code, _out, err = self.nsit("supersede", old, "--rule", "deploys go out on tuesdays", "--why", WHY)
        self.assertEqual(code, 3)
        self.assertIn("nsit update", err)
        self.assertEqual(self.store.get(old).status, "active")

    def test_a_replacement_must_not_copy_a_third_entry(self):
        old = self.add("Deploys go out on Tuesdays.")
        self.add("Use pnpm, not npm.")
        code, _out, _err = self.nsit("supersede", old, "--rule", "Use pnpm not npm", "--why", WHY)
        self.assertEqual(code, 3)
        self.assertEqual(self.store.get(old).status, "active")
        self.assertEqual(len(self.files()), 2)

    def test_only_an_active_entry_can_be_replaced(self):
        old = self.add("Deploys go out on Tuesdays.")
        self.nsit("retire", old, "--why", "No more fixed days.")
        code, _out, err = self.nsit("supersede", old, "--rule", "Deploys go out on Thursdays.", "--why", WHY)
        self.assertEqual(code, 5)
        self.assertIn("is retired", err)


class RetireTest(ProjectCase):
    def test_retire_ends_an_entry_and_says_why(self):
        first = self.add("Leave the pricing page alone.", "--until", "the redesign branch is merged")
        code, out, err = self.nsit("retire", first, "--why", "The redesign branch was merged.", today="2026-12-10")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("retired leave-pricing-page-alone", out)
        entry = self.store.get(first)
        self.assertEqual((entry.status, entry.ended, entry.ended_why), ("retired", "2026-12-10", "The redesign branch was merged."))
        self.assertEqual(entry.rule, "Leave the pricing page alone.")  # the history stays readable

    def test_an_ended_entry_cannot_be_changed_again(self):
        first = self.add("Leave the pricing page alone.")
        self.nsit("retire", first, "--why", "Done.")
        self.assertEqual(self.nsit("retire", first, "--why", "Again.")[0], 5)
        self.assertEqual(self.nsit("update", first, "--why", "Again.")[0], 5)

    def test_retire_needs_a_reason(self):
        first = self.add("Leave the pricing page alone.")
        self.assertEqual(self.nsit("retire", first)[0], 2)
        self.assertEqual(self.nsit("retire", first, "--why", " ")[0], 2)
        self.assertEqual(self.store.get(first).status, "active")


class ListAndShowTest(ProjectCase):
    def test_list(self):
        self.assertEqual(self.nsit("list")[1], "no entries yet\n")
        first = self.add("Use pnpm.", "--command", "npm install")
        second = self.add("Leave the pricing page alone.", "--path", "src/pricing/**", "--until", "the redesign is merged")
        self.nsit("retire", first, "--why", "We moved to bun.")
        code, out, _err = self.nsit("list")
        self.assertEqual(out, "%s  [paths: src/pricing/**]  Leave the pricing page alone.  (until: the redesign is merged)\n" % second)
        code, out, _err = self.nsit("list", "--all")
        self.assertIn("use-pnpm  [commands: npm install]  Use pnpm.  (retired)", out)

    def test_list_when_everything_has_ended(self):
        first = self.add("Use pnpm.")
        self.nsit("retire", first, "--why", "We moved to bun.")
        self.assertIn("no active entries", self.nsit("list")[1])

    def test_list_shows_what_needs_fixing(self):
        self.write(".never-say-it-twice/entries/by-hand.md", "---\nstatus: active\nrule: Use tabs\n---\n")
        self.write(".never-say-it-twice/entries/broken.md", "nothing here\n")
        out = self.nsit("list")[1]
        self.assertIn("by-hand  [everywhere]  Use tabs  (to fix: 'why' is empty; 'who' is empty; 'when' must be a date like 2026-12-06)", out)
        self.assertIn("! broken.md does not start with a '---' line", out)

    def test_show(self):
        first = self.add("Use pnpm.")
        code, out, _err = self.nsit("show", first)
        self.assertEqual((code, out), (0, self.read(first)))
        self.assertEqual(self.nsit("show", "no-such")[0], 5)


class RootTest(ProjectCase):
    def run_in(self, cwd, env):
        import io

        from nsit import cli

        out, err = io.StringIO(), io.StringIO()
        code = cli.main(["add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere", "--who", "t"], cwd=cwd, env=env, out=out, err=err, today=TODAY)
        self.assertEqual(code, 0, err.getvalue())

    def test_the_session_start_hook_says_where_the_store_is(self):
        elsewhere = os.path.join(self.root, "project", "deep", "inside")
        os.makedirs(elsewhere)
        self.run_in(elsewhere, {"NSIT_PROJECT_DIR": os.path.join(self.root, "project")})
        self.assertTrue(os.path.exists(os.path.join(self.root, "project", ".never-say-it-twice", "entries", "use-pnpm.md")))

    def test_without_it_the_current_folder_or_its_repository_store_is_used(self):
        repo = os.path.join(self.root, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, ".never-say-it-twice", "entries"))
        os.makedirs(os.path.join(repo, "src"))
        self.run_in(os.path.join(repo, "src"), {})
        self.assertTrue(os.path.exists(os.path.join(repo, ".never-say-it-twice", "entries", "use-pnpm.md")))


class WrittenFileTest(ProjectCase):
    def test_every_file_the_command_writes_loads_cleanly(self):
        first = self.add('Say "no" to `rm -rf`: it bit us – twice.', "--path", "scripts/**", "--task", "clean-up")
        self.nsit("update", first, "--why", "Lost a day's work in C:\\temp.")
        self.nsit("supersede", first, "--rule", "Ask before deleting folders.", "--why", "Deleting is sometimes right.")
        for name in self.files():
            with open(os.path.join(self.store.dir, name), encoding="utf-8") as handle:
                entry, problems = parse_entry(handle.read())
            self.assertEqual(problems, [], name)
        entries, unreadable = self.store.load()
        self.assertEqual([item.problems for item in entries], [[], []])
        self.assertEqual(unreadable, [])


if __name__ == "__main__":
    unittest.main()
