import os
import shutil
import subprocess
import unittest

from helpers import TODAY, WHY, GitCase, ProjectCase, fake

from nsit import cli
from nsit.store import parse_entry

TOKEN = fake("gh", "p_", "a1B2c3D4e5F6g7H8i9J0", "k1L2m3N4o5P6q7R8")


class AddTest(ProjectCase):
    def test_an_entry_says_rule_why_who_when_where_until_source_and_status(self):
        self.write("src/pages/pricing/index.html", "<h1>Pricing</h1>\n")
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

    def test_a_token_value_said_in_a_sentence_is_refused(self):
        code, _out, err = self.nsit("add", "--rule", "Use token abc123def456 for the mailer sandbox.", "--why", WHY, "--everywhere")
        self.assertEqual(code, 4)
        self.assertIn('the word right after "token", which reads as the secret itself', err)
        self.assertNotIn("abc123def456", err)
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


class UpdateIsNotForAnotherRuleTest(ProjectCase):
    REFUSED = (
        ("Keep lines to 100 characters in this project.", "Keep lines to 120 characters in this project.", "it said 100 and now says 120"),
        ("Two approvals before a merge.", "Three approvals before a merge.", "it said 2 and now says 3"),
        ("Deploy on Thursdays.", "Deploy on Tuesdays.", "it said thursday and now says tuesday"),
        ("Keep the v1 endpoints.", "Keep the v2 endpoints.", "it said v1 and now says v2"),
        ("Target Python 3.8.", "Target Python 3.12.", "it said 3.8 and now says 3.12"),
        ("Use semicolons.", "Do not use semicolons.", 'the same words, with a "not" added or taken away'),
        ("Squash commits before merging.", "Never squash commits before merging.", 'the same words, with a "not" added or taken away'),
        ("Use pnpm.", "Use yarn.", "it has hardly a word in common with the old rule"),
    )
    REFUSED_WITH_A_NEW_REASON = (
        ("Use tabs for indentation.", "Use spaces for indentation."),
        ("Leave src/billing alone.", "Do not touch src/billing."),  # a rewording, refused all the same: the cost is one more command
    )
    THROUGH = (
        ("Every handler in src/api/ returns JSON.", "Every handler in src/http/ returns JSON.", True),  # the place was renamed
        ("Run the linter befor every commit.", "Run the linter before every commit.", False),
        ("Run tests with pnpm test.", "Run the tests with `pnpm test`, never `npm test`.", True),
        ("Keep lines to 100 characters in this project.", "Keep every line to at most 100 characters.", True),
        ("Leave src/billing alone.", "Do not touch src/billing.", False),
        ("No deploys on Fridays.", "No deploys on Fridays or the day before a holiday.", False),
        ("Keep lines short.", "Keep lines to 100 characters.", False),
        ("Never push to main.", "Do not push to main directly.", False),
        ("Use tabs for indentation.", "Use spaces for indentation.", False),  # a limit: no number, no "not", no new reason
    )

    def test_a_decision_that_changed_is_refused_and_the_supersede_line_is_printed(self):
        entry_id = self.add("Keep lines to 100 characters in this project.", "--who", "Marta", "--when", "2026-11-02")
        before = self.read(entry_id)
        code, out, err = self.nsit("update", entry_id, "--rule", "Keep lines to 120 characters in this project.", "--why", "Reviewers found 100 too tight; it's 120 now.")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("nsit: not changed: the new --rule says something else than the entry does (it said 100 and now says 120).\n", err)
        self.assertIn('  the entry: "Keep lines to 100 characters in this project."\n', err)
        self.assertIn("it keeps who decided it and when", err)
        line = "  nsit supersede %s --rule 'Keep lines to 120 characters in this project.' --why 'Reviewers found 100 too tight; it'\\''s 120 now.'\n" % entry_id
        self.assertIn(line, err)
        self.assertEqual(self.read(entry_id), before)  # nothing was written
        code, _out, err = self.nsit("supersede", entry_id, "--rule", "Keep lines to 120 characters in this project.", "--why", "Reviewers found 100 too tight; it's 120 now.")
        self.assertEqual((code, err), (0, ""))
        new = [entry for entry in self.store.load()[0] if entry.status == "active"][0]
        self.assertEqual((new.who, new.when, new.supersedes), ("tester", TODAY, entry_id))  # not Marta, and not her day
        self.assertIn("status: superseded\n", self.read(entry_id))  # and the 100 stays on record

    def test_the_pairs(self):
        for old, new, reason in self.REFUSED:
            self.assertEqual(cli.says_something_else(old, new, False), reason, new)
            self.assertEqual(cli.says_something_else(old, new, True), reason, new)
        for old, new in self.REFUSED_WITH_A_NEW_REASON:
            self.assertEqual(cli.says_something_else(old, new, True), "a new reason comes with it, and the wording is not close to the old one", new)
        for old, new, new_why in self.THROUGH:
            self.assertEqual(cli.says_something_else(old, new, new_why), "", new)

    def test_through_the_command(self):
        for index, (old, new, _reason) in enumerate(self.REFUSED):
            entry_id = self.add(old, "--id", "refused-%d" % index)
            before = self.read(entry_id)
            code, _out, err = self.nsit("update", entry_id, "--rule", new)
            self.assertEqual(code, 2, new)
            self.assertIn("nsit supersede %s --rule '%s' --why '<why it changed>'" % (entry_id, new), err)
            self.assertEqual(self.read(entry_id), before, new)
            os.remove(self.store.path(entry_id))
        for index, (old, new, new_why) in enumerate(self.THROUGH):
            entry_id = self.add(old, "--id", "through-%d" % index)
            code, _out, err = self.nsit("update", entry_id, "--rule", new, *(["--why", "Another reason."] if new_why else []))
            self.assertEqual((code, err), (0, ""), new)
            self.assertIn('rule: "%s"\n' % new, self.read(entry_id))
            os.remove(self.store.path(entry_id))

    def test_the_line_carries_what_else_was_given_and_other_changes_go_through(self):
        entry_id = self.add("Deploy on Thursdays.", "--command", "npm run deploy")
        code, _out, err = self.nsit("update", entry_id, "--rule", "Deploy on Tuesdays.", "--who", "Oleg, ops", "--command", "make deploy", "--until", "the rota changes back")
        self.assertEqual(code, 2)
        self.assertIn("nsit supersede %s --rule 'Deploy on Tuesdays.' --why '<why it changed>' --who 'Oleg, ops' --command 'make deploy' --until 'the rota changes back'\n" % entry_id, err)
        code, _out, err = self.nsit("update", entry_id, "--why", "The ops rota has its quiet day then.", "--command", "make deploy")  # another reason, another scope
        self.assertEqual((code, err), (0, ""))
        code, _out, err = self.nsit("update", entry_id, "--rule", "Deploy on Thursdays.", "--why", "Said again.")  # the same rule
        self.assertEqual((code, err), (0, ""))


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
        self.assertIn("use-pnpm  [commands: npm install]  Use pnpm.  (retired %s)" % TODAY, out)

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


class UntilTest(ProjectCase):
    def test_a_day_is_kept_as_a_day_and_its_weekday_is_said(self):
        code, out, err = self.nsit("add", "--rule", "No deploys.", "--why", "The audit is running.", "--command", "npm run deploy", "--until", " 2026-12-11. ")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  it holds through Friday 2026-12-11; the plugin ends it by itself after that day\n", out)
        self.assertIn('until: "2026-12-11"\n', self.read("no-deploys"))
        self.assertNotIn("until_check", self.read("no-deploys"))

    def test_a_day_that_has_passed_is_refused(self):
        code, _out, err = self.nsit("add", "--rule", "No deploys.", "--why", WHY, "--everywhere", "--until", "2026-12-05")
        self.assertEqual(code, 2)
        self.assertIn("--until 2026-12-05: that day (a Saturday) has already passed; today is Sunday 2026-12-06.", err)
        self.assertEqual(self.files(), [])
        self.assertEqual(self.nsit("add", "--rule", "No deploys.", "--why", WHY, "--everywhere", "--until", TODAY)[0], 0)  # today still holds

    def test_a_day_among_other_words_is_pointed_out(self):
        code, out, _err = self.nsit("add", "--rule", "No deploys.", "--why", WHY, "--everywhere", "--until", "the release on 2026-12-20")
        self.assertEqual(code, 0)
        self.assertIn("note: the day 2026-12-20 stands among other words, so the plugin will not end the entry by itself.", out)
        self.assertIn("nsit update no-deploys --until 2026-12-20", out)

    def test_words_stay_words(self):
        code, out, _err = self.nsit("add", "--rule", "No deploys.", "--why", WHY, "--everywhere", "--until", "the client signs off")
        self.assertEqual(code, 0)
        self.assertNotIn("by itself", out)

    def test_a_path_condition(self):
        code, out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until-path", "./docs/v2-migration.md")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  the plugin ends it by itself when docs/v2-migration.md exists\n", out)
        text = self.read("keep-v1-routes")
        self.assertIn('until: "docs/v2-migration.md exists"\n', text)
        self.assertIn('until_check: "path docs/v2-migration.md"\n', text)

    def test_the_persons_words_are_kept_next_to_the_check(self):
        self.write("src/legacy/old.js", "x\n")
        self.assertEqual(self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until", "the legacy code is deleted", "--until-gone", "src/legacy")[0], 0)
        entry = self.store.get("keep-v1-routes")
        self.assertEqual((entry.until, entry.until_check), ("the legacy code is deleted", "gone src/legacy"))

    def test_a_condition_that_is_already_met_is_refused(self):
        self.write("docs/v2-migration.md", "x\n")
        code, _out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until-path", "docs/v2-migration.md")
        self.assertEqual(code, 2)
        self.assertIn("--until-path: docs/v2-migration.md exists already, so the entry would end at once.", err)
        code, _out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until-gone", "src/legacy")
        self.assertEqual(code, 2)
        self.assertIn("--until-gone: src/legacy is gone already", err)
        self.assertEqual(self.files(), [])

    def test_a_condition_must_stay_inside_the_project(self):
        for flag, value in (("--until-path", "/etc/passwd"), ("--until-gone", "../other"), ("--until-path", "~/notes"), ("--until-branch", "a..b"), ("--until-tag", "a b")):
            code, _out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", flag, value)
            self.assertEqual(code, 2, value)
            self.assertIn(flag + " must be ", err)
        self.assertEqual(self.files(), [])

    def test_one_condition_at_a_time(self):
        code, _out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until-path", "a/b", "--until-gone", "c/d")
        self.assertEqual(code, 2)
        self.assertIn("give one of --until-branch, --until-tag, --until-path and --until-gone", err)

    def test_git_conditions_need_a_repository(self):
        for flag in ("--until-branch", "--until-tag"):
            code, _out, err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", flag, "redesign")
            self.assertEqual(code, 2)
            self.assertIn(flag + " cannot be checked here", err)
            self.assertIn("Say the end in words with --until instead", err)

    def test_update_replaces_the_whole_end(self):
        first = self.add("Keep the v1 routes.", "--until", "the client signs off", "--until-path", "docs/v2-migration.md")
        self.assertEqual(self.nsit("update", first, "--until", "2026-12-20")[0], 0)
        entry = self.store.get(first)
        self.assertEqual((entry.until, entry.until_check), ("2026-12-20", ""))
        self.assertEqual(self.nsit("update", first, "--until-path", "docs/done.md")[0], 0)
        entry = self.store.get(first)
        self.assertEqual((entry.until, entry.until_check), ("docs/done.md exists", "path docs/done.md"))
        self.assertEqual(self.nsit("update", first, "--until", "")[0], 0)
        entry = self.store.get(first)
        self.assertEqual((entry.until, entry.until_check), ("", ""))
        self.assertEqual(self.nsit("update", first, "--why", "Because.")[0], 0)  # and stays as it is when nothing is said about it
        self.assertEqual(self.store.get(first).until, "")

    def test_supersede_carries_the_end_over(self):
        first = self.add("Deploys go out on Tuesdays.", "--task", "deploy", "--until-path", "docs/release-train.md")
        self.assertEqual(self.nsit("supersede", first, "--rule", "Deploys go out on Thursdays.", "--why", WHY)[0], 0)
        entry = self.store.get("deploys-go-out-thursdays")
        self.assertEqual((entry.until, entry.until_check), ("docs/release-train.md exists", "path docs/release-train.md"))

    def test_an_entry_the_plugin_ended_cannot_be_changed_and_shows_in_the_full_list(self):
        from nsit import until

        first = self.add("No deploys.", "--command", "npm run deploy", "--until", TODAY)
        until.end_reached(self.store, self.store.load()[0], self.env, "2026-12-07")
        code, _out, err = self.nsit("update", first, "--until", "2026-12-20", today="2026-12-07")
        self.assertEqual(code, 5)
        self.assertIn("'no-deploys' is expired; it cannot be changed. Add a new entry instead.", err)
        self.assertIn("no active entries", self.nsit("list")[1])
        self.assertIn("no-deploys  [commands: npm run deploy]  No deploys.  (until: 2026-12-06)  (expired 2026-12-07)", self.nsit("list", "--all")[1])
        self.assertEqual(self.nsit("add", "--rule", "No deploys.", "--why", WHY, "--command", "npm run deploy", "--until", "2026-12-20", today="2026-12-07")[0], 0)  # and can be added again


class PathsToComeTest(ProjectCase):
    def test_a_path_without_files_is_noted_as_yet_to_come(self):
        self.write("src/api/users.js", "x\n")
        code, out, _err = self.nsit("add", "--rule", "Plugins register themselves.", "--why", WHY, "--path", "src/plugins/**", "--path", "src/api/**")
        self.assertEqual(code, 0)
        self.assertIn("note: no file matches 'src/plugins/**' yet; the entry applies once one does.", out)
        self.assertNotIn("'src/api/**'", out)
        self.assertIn('paths: ["src/plugins/**", "src/api/**"]\npaths_to_come: ["src/plugins/**"]\n', self.read("plugins-register-themselves"))

    def test_a_path_with_files_is_not(self):
        self.write("src/api/users.js", "x\n")
        first = self.add("Validate input.", "--path", "src/api/**")
        self.assertNotIn("paths_to_come", self.read(first))

    def test_update_keeps_the_note_only_for_paths_that_are_new_or_were_noted(self):
        self.write("src/api/users.js", "x\n")
        first = self.add("Validate input.", "--path", "src/api/**", "--path", "src/plugins/**")
        self.assertEqual(self.store.get(first).paths_to_come, ["src/plugins/**"])
        os.remove(os.path.join(self.root, "src", "api", "users.js"))
        os.rmdir(os.path.join(self.root, "src", "api"))
        self.assertEqual(self.nsit("update", first, "--path", "src/api/**", "--path", "src/plugins/**", "--path", "src/hooks/**")[0], 0)
        self.assertEqual(self.store.get(first).paths_to_come, ["src/plugins/**", "src/hooks/**"])  # src/api had files: it is stale, not to come
        self.assertEqual(self.nsit("update", first, "--everywhere")[0], 0)
        self.assertNotIn("paths_to_come", self.read(first))


class GitUntilTest(GitCase):
    def test_a_branch_condition_notes_where_the_branch_stands(self):
        self.branch_with_work("redesign")
        code, out, err = self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--path", "src/web/**", "--until-branch", "redesign")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("  the plugin ends it by itself when the branch redesign is merged or gone\n", out)
        text = self.read("leave-pricing-page-alone")
        self.assertIn('until: "the branch redesign is merged or gone"\n', text)
        self.assertRegex(text, r'until_check: "branch redesign @[0-9a-f]{12}"\n')
        self.assertEqual(self.nsit("add", "--rule", "Use pnpm.", "--why", WHY, "--everywhere")[0], 0)  # the short commit id is no secret

    def test_a_branch_that_is_not_there_or_has_nothing_of_its_own_is_refused(self):
        code, _out, err = self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", WHY, "--everywhere", "--until-branch", "redesing")
        self.assertEqual(code, 2)
        self.assertIn("--until-branch: there is no branch 'redesing' in this repository (`git branch -a` lists them).", err)
        self.git("branch", "empty")
        code, _out, err = self.nsit("add", "--rule", "Leave the pricing page alone.", "--why", WHY, "--everywhere", "--until-branch", "empty")
        self.assertEqual(code, 2)
        self.assertIn("--until-branch: the branch empty is merged into main already, so the entry would end at once.", err)
        self.assertEqual(self.files(), [])

    def test_a_tag_condition(self):
        code, out, _err = self.nsit("add", "--rule", "Keep the v1 routes.", "--why", WHY, "--everywhere", "--until-tag", "v2.*")
        self.assertEqual(code, 0)
        self.assertIn("the plugin ends it by itself when the tag v2.* exists", out)
        self.git("tag", "v2.0")
        code, _out, err = self.nsit("add", "--rule", "Keep the v1 handlers.", "--why", WHY, "--everywhere", "--until-tag", "v2.0", "--distinct-from", "keep-v1-routes")
        self.assertEqual(code, 2)
        self.assertIn("--until-tag: the tag v2.0 exists already", err)


class BranchInWordsTest(GitCase):
    CHECKED = "  --until names the branch '%s', which is in this repository: the check was added for you, the same as --until-branch %s. The words are kept as you gave them.\n"

    def until(self, words, rule="Leave the pricing page alone."):
        code, out, err = self.nsit("add", "--id", "kept", "--rule", rule, "--why", "The redesign will replace it.", "--path", "src/web/**", "--until", words)
        self.assertEqual((code, err), (0, ""))
        text = self.read("kept")
        self.assertIn('until: "%s"\n' % words, text)  # the words stay as they were given
        os.remove(self.store.path("kept"))
        return out, text

    def test_words_that_name_a_branch_and_say_it_is_merged_get_the_check(self):
        self.branch_with_work("redesign")
        for words in ("the redesign branch is merged", "until branch redesign is merged", "the redesign branch has been merged into main", "Branch redesign gets merged."):
            out, text = self.until(words)
            self.assertRegex(text, r'until_check: "branch redesign @[0-9a-f]{12}"\n', words)
            self.assertIn("  the plugin ends it by itself when the branch redesign is merged or gone\n", out)
            self.assertIn(self.CHECKED % ("redesign", "redesign"), out)

    def test_the_entry_then_ends_by_itself_when_the_branch_is_merged(self):
        self.branch_with_work("redesign")
        code, _out, err = self.nsit("add", "--id", "kept", "--rule", "Leave the pricing page alone.", "--why", "The redesign will replace it.", "--everywhere", "--until", "the redesign branch is merged")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Leave the pricing page alone.", self.starts())
        self.assertIn("status: active\n", self.read("kept"))
        self.git("merge", "-q", "--no-ff", "-m", "merge redesign", "redesign")
        self.assertIn("Ended because the branch redesign is merged into main.", self.starts())
        self.assertIn("status: expired\n", self.read("kept"))

    def test_a_name_that_can_hardly_be_anything_else_counts_without_the_word_branch(self):
        self.branch_with_work("feature/checkout-v2")
        out, text = self.until("feature/checkout-v2 is merged")
        self.assertRegex(text, r'until_check: "branch feature/checkout-v2 @[0-9a-f]{12}"\n')
        self.assertIn(self.CHECKED % ("feature/checkout-v2", "feature/checkout-v2"), out)

    def test_a_plain_word_without_the_word_branch_gets_a_note_and_no_check(self):
        self.branch_with_work("redesign")
        out, text = self.until("the redesign is merged")
        self.assertNotIn("until_check", text)
        self.assertIn("  note: there is a branch 'redesign' here. If --until means that branch, name it, and the plugin ends the entry by itself when it is merged: nsit update kept --until-branch redesign\n", out)
        self.assertNotIn("the plugin ends it by itself", out)

    def test_words_that_are_not_that_stay_words(self):
        self.branch_with_work("redesign")
        self.branch_with_work("checkout", "src/web/checkout.js")
        self.git("branch", "empty")
        for words in (
            "the rewrite branch is merged",  # no such branch
            "the redesign branch is reviewed",  # not merged
            "the redesign branch and the checkout branch are merged",  # two branches
            "the main branch is merged",  # the branch things are merged into
            "the client signs off",
        ):
            out, text = self.until(words)
            self.assertNotIn("until_check", text, words)
            self.assertNotIn("the plugin ends it by itself", out, words)
            self.assertNotIn("note:", out, words)
        out, text = self.until("the empty branch is merged")  # nothing of its own: it counts as merged already
        self.assertNotIn("until_check", text)
        self.assertIn("  note: --until names the branch 'empty', but the branch empty is merged into main already, so the plugin cannot watch for that; the end stays in words\n", out)

    def test_update_and_supersede_read_the_words_too(self):
        self.branch_with_work("redesign")
        entry_id = self.add("Leave the pricing page alone.", "--path", "src/web/**")
        code, out, err = self.nsit("update", entry_id, "--until", "the redesign branch is merged")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.CHECKED % ("redesign", "redesign"), out)
        self.assertRegex(self.read(entry_id), r'until_check: "branch redesign @[0-9a-f]{12}"\n')
        code, out, err = self.nsit("update", entry_id, "--until", "the client signs off")  # a new end replaces the old one, check and all
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("until_check", self.read(entry_id))


class WhoIsNoNameTest(ProjectCase):
    NOTE = "  note: --who '%s' is a word for the person at the keyboard and no name, so the entry says what it says without --who: %s. When someone else decided it, give that name with --who.\n"

    def test_a_word_for_the_person_at_the_keyboard_gets_the_default(self):
        rules = ("Use tabs.", "Sort the imports.", "Squash every merge.", "Tag each release.", "Pin exact versions.", "Lint before a commit.", "Log as JSON.", "Keep handlers thin.", "Name branches by ticket.")
        for rule, who in zip(rules, ("the user", "user", "me", "project owner", "the developer", "The User", "user (me)", "the project owner", "the user at the keyboard")):
            code, out, err = self.nsit("add", "--rule", rule, "--why", WHY, "--everywhere", "--who", who)
            self.assertEqual((code, err), (0, ""), who)
            self.assertIn(self.NOTE % (who, "tester"), out)
            self.assertEqual([entry.who for entry in self.store.load()[0] if entry.rule == rule], ["tester"], who)

    def test_a_name_or_a_role_of_someone_else_is_kept(self):
        rules = ("Use tabs.", "Sort the imports.", "Squash every merge.", "Tag each release.", "Pin exact versions.", "Lint before a commit.", "Log as JSON.")
        for rule, who in zip(rules, ("Marta", "Marta (project owner)", "the client", "product owner", "the team", "Ada, the developer", "Dev Patel")):
            code, out, err = self.nsit("add", "--rule", rule, "--why", WHY, "--everywhere", "--who", who)
            self.assertEqual((code, err), (0, ""), who)
            self.assertNotIn("note: --who", out)
            self.assertEqual([entry.who for entry in self.store.load()[0] if entry.rule == rule], [who], who)

    def test_next_to_a_name_a_whole_part_that_is_only_such_a_word_becomes_their_name(self):
        rules = ("Use tabs.", "Sort the imports.", "Squash every merge.", "Tag each release.", "Pin exact versions.", "Lint before a commit.", "Log as JSON.")
        for rule, (who, wanted) in zip(rules, (
            ("Marta, with the user", "Marta, with tester"),
            ("Marta and me", "Marta and tester"),
            ("me and Oleg", "tester and Oleg"),
            ("the user and Marta", "tester and Marta"),
            ("Marta & I", "Marta & tester"),
            ("Marta and I", "Marta and tester"),
            ("Marta, team lead, and the user", "Marta, team lead, and tester"),
        )):
            code, out, err = self.nsit("add", "--rule", rule, "--why", WHY, "--everywhere", "--who", who)
            self.assertEqual((code, err), (0, ""), who)
            self.assertIn("  note: in --who '%s' the words for the person at the keyboard name nobody, so the entry says the name it uses without --who in their place: %s\n" % (who, wanted), out)
            self.assertEqual([entry.who for entry in self.store.load()[0] if entry.rule == rule], [wanted], who)

    def test_everything_else_in_who_stays_as_given(self):
        rules = (
            "Use tabs.", "Sort the imports.", "Squash every merge.", "Tag each release.", "Pin exact versions.", "Lint before a commit.", "Log as JSON.",
            "Keep handlers thin.", "Name branches by ticket.", "Write tests first.", "Use UTC everywhere.", "No wildcard imports.", "Review every migration.", "Cache nothing in views.",
        )
        for rule, who in zip(rules, (
            "I. Petrov", "J. I. Smith", "Dana, user researcher", "Marta, the user experience lead", "User Support team",  # an initial, a role
            "Oleg, on behalf of the user", "Anna (I agreed)", "Oleg (asked by the current user)",  # not a whole part
            "Marta, developer", "Marta, project owner", "Ivan", "Marta, the user's manager", "Meike", "Marta, team lead",
        )):
            code, out, err = self.nsit("add", "--rule", rule, "--why", WHY, "--everywhere", "--who", who)
            self.assertEqual((code, err), (0, ""), who)
            self.assertNotIn("note:", out, who)
            self.assertEqual([entry.who for entry in self.store.load()[0] if entry.rule == rule], [who], who)

    def test_a_who_that_says_nothing_gets_the_default(self):
        note = "  note: --who '%s' names nobody, so the entry says what it says without --who: %s. When someone else decided it, give that name with --who.\n"
        rules = ("Use tabs.", "Sort the imports.", "Squash every merge.", "Tag each release.", "Pin exact versions.", "Lint before a commit.", "Log as JSON.", "Keep handlers thin.")
        for rule, who in zip(rules, ("not stated", "unknown", "unspecified", "n/a", "none", "Not stated.", "N/A", "not specified")):
            code, out, err = self.nsit("add", "--rule", rule, "--why", WHY, "--everywhere", "--who", who)
            self.assertEqual((code, err), (0, ""), who)
            self.assertIn(note % (who, "tester"), out)
            self.assertEqual([entry.who for entry in self.store.load()[0] if entry.rule == rule], ["tester"], who)
        code, out, err = self.nsit("add", "--source", "failure", "--who", "unknown", "--command", "make test", "--rule", "Run make setup once before make test.", "--why", "The test database is made by it.")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(note % ("unknown", "nobody: learned from a failed command"), out)
        entry_id = self.add("Deploys are on Thursdays.", "--who", "Marta")
        code, out, err = self.nsit("update", entry_id, "--who", "not stated")
        self.assertEqual((code, err), (0, ""))
        self.assertIn('who: "tester"\n', self.read(entry_id))

    def test_for_a_lesson_the_default_is_nobody(self):
        code, out, err = self.nsit("add", "--source", "failure", "--who", "the user", "--command", "make test", "--rule", "Run make setup once before make test.", "--why", "The test database is made by it.")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.NOTE % ("the user", "nobody: learned from a failed command"), out)
        self.assertIn('who: "nobody: learned from a failed command"\n', self.read("run-make-setup-once-before-make"))

    def test_update_and_supersede_do_the_same(self):
        entry_id = self.add("Use tabs.", "--who", "Marta")
        code, out, err = self.nsit("update", entry_id, "--who", "the user")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.NOTE % ("the user", "tester"), out)
        self.assertIn('who: "tester"\n', self.read(entry_id))
        code, out, err = self.nsit("supersede", entry_id, "--rule", "Use two spaces.", "--why", "The formatter does.", "--who", "project owner")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(self.NOTE % ("project owner", "tester"), out)
        self.assertEqual(self.nsit("update", "use-two-spaces", "--who", "Oleg")[0], 0)
        self.assertIn('who: "Oleg"\n', self.read("use-two-spaces"))


class LessonTest(ProjectCase):
    def test_nobody_decided_a_lesson(self):
        code, out, err = self.nsit("add", "--source", "failure", "--command", "make test", "--rule", "Run make setup once before make test.", "--why", "The test database is made by it.")
        self.assertEqual(code, 0, err)
        self.assertIn("  nobody: learned from a failed command, 2026-12-06; applies: commands: make test", out)
        self.assertIn('who: "nobody: learned from a failed command"\n', self.read("run-make-setup-once-before-make"))
        code, _out, err = self.nsit("add", "--source", "failure", "--who", "Marta, who found it", "--command", "make lint", "--rule", "Run make lint with LINT_FAST=1.", "--why", "The full run needs the network.")
        self.assertEqual(code, 0, err)
        self.assertIn('who: "Marta, who found it"\n', self.read("run-make-lint-lint-fast-1"))
        self.assertIn('who: "tester"\n', self.read(self.add("Use tabs.")))  # a decision keeps the person's name

    def test_a_command_the_rule_names_and_the_entry_does_not_come_up_for_gets_a_note(self):
        rule = "Run tests with `make test`, not pytest; on a fresh checkout run `make setup` first."
        code, out, err = self.nsit("add", "--id", "tests", "--source", "failure", "--command", "pytest", "--rule", rule, "--why", "pytest is not installed; the test database is made by make setup.")
        self.assertEqual((code, err), (0, ""))
        self.assertIn(
            "  note: the rule names `make test` and `make setup`, and the entry comes up only for: commands: pytest. A session that runs "
            "one of them without that will not be given it again. If the lesson is about them too, add: "
            "nsit update tests --command 'pytest' --command 'make test' --command 'make setup'\n",
            out,
        )
        self.assertEqual(self.store.get("tests").commands, ["pytest"])  # only a note: nothing is changed
        code, out, err = self.nsit("update", "tests", "--command", "pytest", "--command", "make test", "--command", "make setup")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.store.get("tests").commands, ["pytest", "make test", "make setup"])

    def test_no_note_when_the_commands_are_all_there_or_the_rule_names_none(self):
        for index, (rule, flags) in enumerate((
            ("Run `make setup` before `make test`.", ["--command", "make test", "--command", "make setup"]),
            ("Run `make setup` before `make test`.", ["--command", "make *"]),
            ("Run make setup before make test.", ["--command", "pytest"]),  # no backticks: nothing is read out of plain words
            ("Run `make setup` first: it makes `.cache/testdb.json`, which `unittest` needs.", ["--command", "make setup"]),
            ("Run `make setup` before `make test`.", ["--everywhere"]),  # listed in full in every session anyway
        )):
            code, out, err = self.nsit("add", "--id", "lesson-%d" % index, "--source", "failure", "--rule", rule, "--why", WHY, *flags)
            self.assertEqual((code, err), (0, ""), rule)
            self.assertNotIn("note: the rule names", out, rule)
            os.remove(self.store.path("lesson-%d" % index))
        code, out, err = self.nsit("add", "--rule", "Run `make setup` before `make test`.", "--why", WHY, "--command", "pytest")  # a decision, no lesson
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("note: the rule names", out)

    def test_the_note_keeps_the_rest_of_the_scope_and_reads_longer_commands(self):
        rule = "Run `python -m pytest tests/unit` through `npm run test:py`, after `./scripts/seed.sh`."
        code, out, err = self.nsit("add", "--id", "py", "--source", "failure", "--command", "python -m pytest", "--path", "tests/**", "--rule", rule, "--why", WHY)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("the rule names `npm run` and `./scripts/seed.sh`, and the entry comes up only for: paths: tests/**; commands: python -m pytest.", out)
        self.assertIn("add: nsit update py --path 'tests/**' --command 'python -m pytest' --command 'npm run' --command './scripts/seed.sh'\n", out)

    def test_an_entry_that_turns_out_to_be_a_lesson_loses_the_name_it_got_by_default(self):
        entry_id = self.add("Run make setup once before make test.", "--command", "make test")
        self.assertEqual(self.nsit("update", entry_id, "--source", "failure")[0], 0)
        self.assertIn('who: "nobody: learned from a failed command"\n', self.read(entry_id))
        other = self.add("Run make gen before the build.", "--command", "make build", "--who", "Marta")
        self.assertEqual(self.nsit("update", other, "--source", "failure")[0], 0)
        self.assertIn('who: "Marta"\n', self.read(other))


class MovedPathTest(ProjectCase):
    def test_words_that_still_name_the_old_place_are_pointed_out(self):
        self.write("src/http/users.js", "x")
        entry_id = self.add("Every handler in src/api/ starts with an owner line.", "--path", "src/api/**")
        code, out, err = self.nsit("update", entry_id, "--path", "src/http/**")
        self.assertEqual(code, 0, err)
        self.assertIn("  note: the entry's words still name `src/api`, which is no longer among its paths. If they are outdated, put them right: nsit update %s --rule '...'" % entry_id, out)
        code, out, _err = self.nsit("update", entry_id, "--rule", "Every handler in src/http/ starts with an owner line.")
        self.assertEqual(code, 0)
        self.assertNotIn("still name", out)

    def test_no_note_when_the_words_fit_or_the_path_stays(self):
        self.write("src/http/users.js", "x")
        self.write("src/api/users.js", "x")
        one = self.add("Every handler starts with an owner line.", "--path", "src/api/**")
        self.assertNotIn("still name", self.nsit("update", one, "--path", "src/http/**")[1])
        two = self.add("Handlers in src/api/ validate their input.", "--path", "src/api/**")
        self.assertNotIn("still name", self.nsit("update", two, "--path", "src/api/**", "--path", "src/http/**")[1])  # the old place is still one of its paths
        three = self.add("Files in src/api/v1 are frozen.", "--path", "src/api/v1/**")
        self.assertNotIn("still name", self.nsit("update", three, "--path", "src/api/**")[1])  # wider now: the words still fit
        four = self.add("The reason names src/api only.", "--why", "It was so in src/api before the move.", "--path", "src/api/**")
        self.assertIn("still name `src/api`", self.nsit("update", four, "--path", "src/http/**")[1])


class BreaksTest(ProjectCase):
    RULE = "Never edit generated/ by hand; change the schema and run make gen."

    def guarded(self, *more):
        code, out, err = self.nsit("add", "--id", "no-edits", "--rule", self.RULE, "--why", "The generator overwrites the files.", "--breaks-path", "generated/**", *more)
        self.assertEqual(code, 0, err)
        return out

    def test_an_entry_names_what_breaks_it(self):
        out = self.guarded("--breaks-command", "npm run gen:clean", "--instead", "Run make gen.")
        self.assertIn("breaks it: running `npm run gen:clean`; changing `generated/**`; that is held back once per session, and blocked from the first time it is done anyway", out)
        text = self.read("no-edits")
        self.assertIn('breaks_commands: ["npm run gen:clean"]\n', text)
        self.assertIn('breaks_paths: ["generated/**"]\n', text)
        self.assertIn('instead: "Run make gen."\n', text)
        self.assertNotIn("block", text)
        self.assertNotIn("broken", text)
        # With no scope given, it applies where it can be broken.
        self.assertIn("applies: scoped\n", text)
        self.assertIn('paths: ["generated/**"]\n', text)
        self.assertIn('commands: ["npm run gen:clean"]\n', text)

    def test_what_breaks_it_is_not_where_it_applies(self):
        code, _out, err = self.nsit("add", "--id", "pnpm", "--rule", "Install with pnpm.", "--why", WHY, "--task", "dependency", "--breaks-command", "npm install*")
        self.assertEqual(code, 0, err)
        text = self.read("pnpm")
        self.assertIn('tasks: ["dependency"]\n', text)
        self.assertNotIn("commands:", text.replace("breaks_commands:", ""))
        self.assertEqual(self.nsit("add", "--rule", "Never push to main.", "--why", WHY, "--everywhere", "--breaks-command", "git push * main")[0], 0)

    def test_broken_counts_a_breach_and_turns_the_block_on(self):
        self.guarded()
        code, out, err = self.nsit("update", "no-edits", "--broken", today="2026-12-07")
        self.assertEqual(code, 0, err)
        self.assertIn("blocked: the plugin denies changing `generated/**` from now on, in every session; only the person can lift that", out)
        text = self.read("no-edits")
        for line in ("block: on\n", "block_since: 2026-12-07\n", 'block_why: "The person said the rule was broken again."\n', "broken: 1\n", "broken_last: 2026-12-07\n"):
            self.assertIn(line, text)
        self.assertEqual(self.nsit("update", "no-edits", "--broken", today="2026-12-09")[0], 0)  # said again: counted again
        text = self.read("no-edits")
        self.assertIn("block_since: 2026-12-07\n", text)
        self.assertIn("broken: 2\n", text)
        self.assertIn("broken_last: 2026-12-09\n", text)

    def test_block_alone_turns_it_on_and_counts_nothing(self):
        self.guarded()
        code, out, err = self.nsit("update", "no-edits", "--block", today="2026-12-07")
        self.assertEqual(code, 0, err)
        self.assertIn("blocked: the plugin denies changing `generated/**`", out)
        text = self.read("no-edits")
        self.assertIn("block: on\n", text)
        self.assertIn('block_why: "Turned on with --block, without a counted breach."\n', text)  # nobody said it was broken
        self.assertNotIn("broken", text)

    def test_the_reason_for_a_block_can_be_given(self):
        out = self.guarded("--block", "--block-why", "Ada: so that it cannot be done by habit.")
        self.assertIn("blocked:", out)
        text = self.read("no-edits")
        self.assertIn('block_why: "Ada: so that it cannot be done by habit."\n', text)
        self.assertNotIn("broken", text)
        self.assertEqual(self.nsit("update", "no-edits", "--block-why", "Ada and Tom agreed on it.")[0], 0)  # the block is on: its reason can be put right
        self.assertIn('block_why: "Ada and Tom agreed on it."\n', self.read("no-edits"))
        self.assertEqual(self.nsit("update", "no-edits", "--broken", "--block-why", "Tom: edited by hand again.")[0], 0)
        text = self.read("no-edits")
        self.assertIn('block_why: "Tom: edited by hand again."\n', text)
        self.assertIn("broken: 1\n", text)
        self.add("Use tabs.")
        code, _out, err = self.nsit("update", "use-tabs", "--block-why", "no block here")
        self.assertEqual(code, 2)
        self.assertIn("--block-why goes with --block or --broken", err)

    def test_an_entry_is_made_together_with_its_block(self):
        out = self.guarded("--broken", "--source", "CLAUDE.md")
        self.assertIn("blocked: the plugin denies changing `generated/**`", out)
        text = self.read("no-edits")
        self.assertIn("block: on\n", text)
        self.assertIn('source: "CLAUDE.md"\n', text)
        self.assertIn("(blocked: changing `generated/**`)", self.nsit("list")[1])

    def test_a_block_needs_an_action_to_deny(self):
        self.add("Use tabs.")
        code, _out, err = self.nsit("update", "use-tabs", "--block")
        self.assertEqual(code, 2)
        self.assertIn("a block needs the action that breaks the rule", err)
        self.assertEqual(self.nsit("update", "use-tabs", "--broken")[0], 2)
        self.assertEqual(self.nsit("add", "--rule", "Use spaces.", "--why", WHY, "--everywhere", "--block")[0], 2)
        self.assertEqual(self.nsit("update", "use-tabs", "--breaks-command", "* --tabs")[0], 2)
        self.assertEqual(self.nsit("update", "use-tabs", "--breaks-command", "prettier --use-tabs*", "--block")[0], 0)
        self.assertIn("block: on\n", self.read("use-tabs"))

    def test_the_actions_can_be_replaced_or_taken_away(self):
        self.guarded("--broken")
        self.assertEqual(self.nsit("update", "no-edits", "--breaks-path", "src/generated/**")[0], 0)
        text = self.read("no-edits")
        self.assertIn('breaks_paths: ["src/generated/**"]\n', text)
        self.assertIn("block: on\n", text)
        code, _out, err = self.nsit("update", "no-edits", "--no-breaks", "--block")
        self.assertEqual(code, 2)
        self.assertIn("--no-breaks cannot go together with", err)
        self.assertEqual(self.nsit("update", "no-edits", "--no-breaks")[0], 0)
        text = self.read("no-edits")
        self.assertNotIn("breaks_", text)
        self.assertNotIn("block", text)
        self.assertIn("broken: 1\n", text)  # what happened stays
        self.assertIn("status: active\n", text)

    def test_unblock_lifts_the_block_and_keeps_the_rule(self):
        self.guarded()
        code, _out, err = self.nsit("unblock", "no-edits", "--why", "x")
        self.assertEqual(code, 2)
        self.assertIn("'no-edits' has no block", err)
        self.nsit("update", "no-edits", "--broken")
        self.assertEqual(self.nsit("unblock", "no-edits")[0], 2)  # --why is required
        self.assertEqual(self.nsit("unblock", "no-edits", "--why", "  ")[0], 2)
        code, out, err = self.nsit("unblock", "no-edits", "--why", "Ada: the generator is gone.", today="2026-12-08")
        self.assertEqual(code, 0, err)
        self.assertIn("lifted the block of no-edits", out)
        self.assertIn("changing `generated/**` is held back once per session again, as a reminder, and no longer denied", out)
        text = self.read("no-edits")
        for line in ("status: active\n", "block: off\n", "block_since: 2026-12-08\n", 'block_why: "Lifted: Ada: the generator is gone."\n', "broken: 1\n"):
            self.assertIn(line, text)
        self.assertEqual(self.nsit("unblock", "no-edits", "--why", "again")[0], 2)
        self.assertEqual(self.nsit("unblock", "no-such-entry", "--why", "x")[0], 5)

    def test_allow_changes_nothing_in_the_store(self):
        self.guarded("--block")
        before = self.read("no-edits")
        code, out, _err = self.nsit("allow", "no-edits", "--why", "Ada: the generator is down today.")
        self.assertEqual(code, 0)
        self.assertIn("allowed for the rest of this turn: changing `generated/**` (entry no-edits)", out)
        self.assertIn("the block stays on", out)
        self.assertIn("only inside a Claude Code session", out)
        self.assertEqual(self.read("no-edits"), before)
        self.assertNotIn("only inside", self.nsit("allow", "no-edits", "--why", "x", env=dict(self.env, CLAUDECODE="1"))[1])
        self.assertEqual(self.nsit("allow", "no-edits")[0], 2)

    def test_a_new_rule_in_its_place_keeps_what_breaks_it_and_the_block(self):
        self.guarded("--broken", "--instead", "Run make gen.")
        code, out, err = self.nsit("supersede", "no-edits", "--rule", "Generated files are changed through the schema only, with make gen-all.", "--why", "The generator moved.")
        self.assertEqual(code, 0, err)
        new = out.split()[1]
        text = self.read(new)
        for line in ('breaks_paths: ["generated/**"]\n', 'instead: "Run make gen."\n', "block: on\n", "broken: 1\n"):
            self.assertIn(line, text)
        self.assertIn("status: superseded\n", self.read("no-edits"))
        code, out, err = self.nsit("supersede", new, "--rule", "Generated files may be patched by hand for hotfixes only.", "--why", "Ada.", "--no-breaks")
        self.assertEqual(code, 0, err)
        self.assertNotIn("block", self.read(out.split()[1]))

    def test_a_secret_among_the_new_fields_is_refused(self):
        secret = fake("ghp_", "0123456789abcdefghij", "0123456789ABCDEFGHIJ")
        code, _out, err = self.nsit("add", "--rule", "No pushes by hand.", "--why", WHY, "--breaks-command", "git push*", "--instead", "Push with the token %s." % secret)
        self.assertEqual(code, 4, err)
        self.assertNotIn(secret, err)
        self.assertEqual(self.nsit("add", "--rule", "No pushes by hand.", "--why", WHY, "--breaks-command", "git push " + fake("https", "://user", ":", secret, "@example.com/x"))[0], 4)
        self.assertEqual(self.files(), [])

    def test_a_block_written_by_hand_without_an_action_is_named_as_a_problem(self):
        self.write(".never-say-it-twice/entries/odd.md", '---\nid: odd\nstatus: active\nrule: "R."\nwhy: "W."\nwho: "A"\nwhen: 2026-12-01\napplies: everywhere\nblock: on\nbroken: many\n---\n')
        listed = self.nsit("list")[1]
        self.assertIn("'block' is on, but no action is named", listed)
        self.assertIn("'broken' must be a number", listed)


if __name__ == "__main__":
    unittest.main()
