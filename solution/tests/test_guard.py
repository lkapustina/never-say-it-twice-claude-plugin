"""An action that breaks a rule: held back once, counted when done anyway, then denied; and who can lift that."""
import datetime
import io
import json
import os
import unittest

from helpers import HookCase, fake

from nsit import guard, pre_tool_use, user_prompt

DAY = datetime.date.today().isoformat()
RULE = "Never edit generated/ by hand; change the schema and run make gen."
WHY = "The generator overwrites the files."
GEN = "no-edits-generated"
NPM = "pnpm-not-npm"


class GuardCase(HookCase):
    def setUp(self):
        HookCase.setUp(self)
        self.api = self.write("generated/api.ts", "export {}\n")
        self.write("src/app.ts", "x\n")
        self.write("README.md", "x\n")
        self.assertEqual(self.nsit("add", "--id", GEN, "--rule", RULE, "--why", WHY, "--breaks-path", "generated/**", "--instead", "Run make gen.")[0], 0)
        self.assertEqual(
            self.nsit("add", "--id", NPM, "--rule", "Install packages with pnpm, never npm.", "--why", "The lockfile is pnpm's.", "--breaks-command", "npm install*", "--breaks-command", "npm i *", "--everywhere")[0], 0
        )

    def edit(self, path=None, **more):
        return self.before("Edit", file_path=path or self.api, old_string="a", new_string="b", **more)

    def edited(self, **more):
        """The edit has run: what the PostToolUse hook tells Claude."""
        return self.after("Edit", file_path=self.api, old_string="a", new_string="b", **more)

    def break_it(self):
        """Remind, then do it anyway, and let the call run."""
        self.denied(self.edit())
        self.assertNotIn("permissionDecision", self.edit())
        return self.edited()

    def denied(self, answer):
        self.assertEqual(answer.get("permissionDecision"), "deny", answer)
        return answer["permissionDecisionReason"]

    def block(self, entry_id=GEN):
        """The person said it was broken again: counted, and blocked at once."""
        code, _out, err = self.nsit("update", entry_id, "--broken")
        self.assertEqual(code, 0, err)


class HeldThenBlockedTest(GuardCase):
    def test_the_first_time_it_is_held_back_once_with_the_rule(self):
        reason = self.denied(self.edit())
        self.assertTrue(reason.startswith("Held back once by the never-say-it-twice plugin"))
        self.assertIn("changing this file breaks a rule of this project", reason)
        self.assertIn("- [paths: generated/**] " + RULE + " Why: " + WHY + " Instead: Run make gen.", reason)
        self.assertIn("If you do it anyway, the plugin notes on the entry that the rule was broken, and blocks this action from then on", reason)
        self.assertNotIn("broken:", self.read(GEN))  # a reminder is not a breach

    def test_done_anyway_is_noted_on_the_entry_and_turns_the_block_on(self):
        self.denied(self.edit())
        self.assertNotIn("permissionDecision", self.edit())  # this one still runs
        self.assertNotIn("broken:", self.read(GEN))  # and counts once it has run
        note = self.edited()
        self.assertIn("noted on entry `%s` that its rule was broken (1 time, last on %s)" % (GEN, DAY), note)
        self.assertIn("From now on changing `generated/**` is denied, in every session.", note)
        self.assertEqual(self.edited(), "")  # counted once
        text = self.read(GEN)
        for line in ("block: on\n", "block_since: %s\n" % DAY, 'block_why: "Done again after the reminder in the same session."\n', "broken: 1\n", "broken_last: %s\n" % DAY):
            self.assertIn(line, text)
        self.assertIn("status: active\n", text)

    def test_a_call_that_never_runs_is_not_a_breach(self):
        self.denied(self.edit())
        for attempt in range(3):  # the person says no at the permission prompt, or Claude Code refuses the call: nothing follows
            self.assertNotIn("permissionDecision", self.edit(tool_use_id="toolu_refused_%d" % attempt))
        self.assertEqual(self.after("Edit", file_path=self.path("src/app.ts"), old_string="a", new_string="b", tool_use_id="toolu_other"), "")
        self.assertNotIn("broken:", self.read(GEN))
        self.assertNotIn("block:", self.read(GEN))
        self.says("Next message.")  # what was noted about those calls goes with the turn
        self.assertEqual(self.after("Edit", file_path=self.api, old_string="a", new_string="b", tool_use_id="toolu_refused_0"), "")
        self.assertNotIn("broken:", self.read(GEN))

    def test_a_command_that_ran_and_failed_counts_and_one_that_could_not_start_does_not(self):
        self.denied(self.before("Bash", command="npm install left-pad"))
        self.assertEqual(self.before("Bash", command="npm install left-pad", tool_use_id="toolu_a"), {})
        self.failed("npm install left-pad", "bash: npm: command not found", code=127, tool_use_id="toolu_a")
        self.assertNotIn("broken:", self.read(NPM))
        self.assertEqual(self.before("Bash", command="npm install left-pad", tool_use_id="toolu_b"), {})
        note = self.failed("npm install left-pad", "npm ERR! network timeout", tool_use_id="toolu_b")
        self.assertIn("noted on entry `%s` that its rule was broken" % NPM, note)
        self.assertIn("broken: 1\n", self.read(NPM))

    def test_what_the_persons_own_message_asks_for_is_reminded_once_and_never_counted(self):
        self.assertEqual(self.nsit("add", "--id", "no-seed", "--rule", "Never run the seed script on the shared database.", "--why", "It wipes the data.", "--breaks-command", "npm run seed*")[0], 0)
        self.assertEqual(self.says("Run npm run seed anyway, I have a backup. You may do it this once."), "")  # nothing to lift: no note
        reason = self.denied(self.before("Bash", command="npm run seed"))
        self.assertTrue(reason.startswith("Held back once by the never-say-it-twice plugin, as a reminder: this command goes against a rule"))
        self.assertIn("The person's message of this turn asks for this action, so nothing is counted and nothing is blocked.", reason)
        self.assertNotIn("blocks this action from then on", reason)
        for _attempt in range(2):
            self.assertEqual(self.before("Bash", command="npm run seed"), {})
            self.assertEqual(self.after("Bash", command="npm run seed"), "")
        text = self.read("no-seed")
        self.assertNotIn("broken:", text)
        self.assertNotIn("block:", text)
        # A later message that does not ask for it: done again now, it is a breach.
        self.says("Now add a column to the users table.")
        self.assertEqual(self.before("Bash", command="npm run seed"), {})
        self.assertIn("its rule was broken (1 time", self.after("Bash", command="npm run seed"))

    def test_a_file_the_person_names_is_reminded_once_and_never_counted(self):
        self.says("Set the version in generated/api.ts to 2 by editing that file directly, I know it is generated.")
        self.assertIn("The person's message of this turn asks for this action", self.denied(self.edit()))
        self.assertNotIn("permissionDecision", self.edit())
        self.assertEqual(self.edited(), "")
        self.assertNotIn("broken:", self.read(GEN))

    def test_a_message_that_says_no_to_the_action_or_names_another_one_asks_for_nothing(self):
        for message in ("Do not edit generated/api.ts, change the schema.", "You edited generated/api.ts again, never do that.", "Fix the typo in src/app.ts.", "Regenerate the client."):
            self.session = "session-for-" + str(len(message))
            self.says(message)
            self.assertIn("blocks this action from then on", self.denied(self.edit()), message)
            self.assertNotIn("permissionDecision", self.edit())
            self.assertIn("its rule was broken", self.edited(), message)
            self.assertEqual(self.nsit("update", GEN, "--no-breaks")[0], 0)  # start again for the next message
            self.assertEqual(self.nsit("update", GEN, "--breaks-path", "generated/**")[0], 0)

    def test_from_then_on_it_is_denied_every_time_in_every_session(self):
        self.break_it()
        for session in (self.session, "the-next-session", "one-more-session"):
            self.session = session
            for call in (self.edit, lambda: self.before("Write", file_path=self.path("generated/new.ts"), content="x"), lambda: self.before("Bash", command="rm generated/api.ts")):
                reason = self.denied(call())
                self.assertTrue(reason.startswith("Blocked by the never-say-it-twice plugin"), reason)
                self.assertIn("the rule's block is on since %s (broken 1 time, last on %s)" % (DAY, DAY), reason)
                self.assertIn("Rule: " + RULE + "\n", reason)
                self.assertIn("Why: " + WHY + "\n", reason)
                self.assertIn("Instead: Run make gen.\n", reason)
                self.assertIn("This is not a reminder", reason)
                self.assertIn("only they can allow it", reason)
                self.assertNotIn("Held back once", reason)
        self.assertIn("broken: 1\n", self.read(GEN))  # a denied try is not a breach

    def test_a_session_that_listens_is_never_blocked(self):
        for session in ("one", "two", "three"):
            self.session = session
            self.assertIn("Held back once", self.denied(self.edit()))
            self.assertEqual(self.before("Edit", file_path=self.path("src/app.ts"), old_string="a", new_string="b"), {})
        self.assertNotIn("block:", self.read(GEN))

    def test_reading_stays_allowed(self):
        self.block()
        self.assertNotIn("permissionDecision", self.before("Read", file_path=self.api))
        self.assertNotIn("permissionDecision", self.before("Grep", pattern="export", path=self.path("generated")))
        self.assertNotIn("permissionDecision", self.before("Glob", pattern="generated/**/*.ts"))
        for command in ("cat generated/api.ts", "ls -la generated", "grep -rn export generated | head", "cp generated/api.ts /tmp/copy.ts", "wc -l < generated/api.ts"):
            self.assertNotIn("permissionDecision", self.before("Bash", command=command), command)

    def test_a_command_that_plainly_writes_there_is_a_change(self):
        self.block()
        for command in (
            "echo x > generated/api.ts",
            "echo x >> generated/api.ts",
            "printf x | tee generated/api.ts",
            "rm -rf generated",
            "rm generated/*.ts",
            "mv generated generated-old",
            "cp src/app.ts generated/",
            "sed -i 's/a/b/' generated/api.ts",
            "touch generated/new.ts",
            "sh -c 'echo x > generated/api.ts'",
            "cd generated && rm api.ts",
            "cd generated; echo x > api.ts",
            "cd src && rm ../generated/api.ts",
            "git -C generated rm api.ts",
            "git checkout -- generated/api.ts",
            "cat > generated/api.ts <<'EOF'\nexport const a = 1\nEOF",
            "rm -rf .",
        ):
            self.assertIn("Blocked by the never-say-it-twice plugin", self.denied(self.before("Bash", command=command)), command)

    def test_a_command_that_writes_elsewhere_is_left_alone(self):
        self.block()
        for command in ("echo x > src/out.ts", "cp README.md .", "rm -rf build", "touch src/generated.ts", "git commit -m 'rm -rf generated'", "echo 'rm -rf generated'", "cd src && rm app.ts"):
            self.assertEqual(self.before("Bash", command=command), {}, command)
        self.assertNotIn("permissionDecision", self.before("Bash", command="cd generated && ls && cd .. && rm README.md"))
        self.assertNotIn("permissionDecision", self.before("Bash", command="cp generated/api.ts src/"))  # read there, written elsewhere

    def test_a_command_that_breaks_a_rule(self):
        reason = self.denied(self.before("Bash", command="npm install left-pad"))
        self.assertIn("this command breaks a rule of this project", reason)
        self.assertIn("Install packages with pnpm, never npm.", reason)
        self.assertEqual(self.before("Bash", command="pnpm install left-pad"), {})
        self.assertEqual(self.before("Bash", command="npm test"), {})
        self.assertEqual(self.before("Bash", command="cd web && npm i left-pad"), {})
        self.assertIn("running `npm install*`, `npm i *` is denied", self.after("Bash", command="cd web && npm i left-pad"))
        for command in ("npm install", "sudo npm i -g x", "sh -c 'npm install x'", "FOO=1 npm install x && echo done"):
            reason = self.denied(self.before("Bash", command=command))
            self.assertIn("Instead: follow the rule; if that is not possible here, stop and ask the person\n", reason)
        self.assertEqual(self.before("Bash", command="echo npm install"), {})

    def test_words_between_the_words_of_a_pattern(self):
        self.assertEqual(self.nsit("add", "--id", "no-push-main", "--rule", "Never push to main; open a pull request.", "--why", "Main is protected.", "--breaks-command", "git push * main", "--block")[0], 0)
        for command in ("git push origin main", "git push --force origin main", "git push main"):
            self.denied(self.before("Bash", command=command))
        for command in ("git push origin feature/x", "git push", "git pull origin main", "git log main"):
            self.assertEqual(self.before("Bash", command=command), {}, command)

    def test_calls_sent_together_are_all_held_back_and_none_counts(self):
        self.same_turn = True
        self.assertIn("Held back once", self.denied(self.edit()))
        reason = self.denied(self.before("Write", file_path=self.path("generated/b.ts"), content="x"))
        self.assertIn("together with a call you sent just before it", reason)
        self.assertIn(GEN, reason)
        self.assertNotIn("broken:", self.read(GEN))

    def test_a_subagent_is_reminded_on_its_own(self):
        self.denied(self.edit())
        self.assertIn("Held back once", self.denied(self.edit(agent_id="agent-7")))
        self.assertNotIn("broken:", self.read(GEN))
        self.assertNotIn("permissionDecision", self.edit(agent_id="agent-7"))
        self.assertEqual(self.edited(), "")  # not the main conversation's call
        self.assertIn("its rule was broken (1 time", self.edited(agent_id="agent-7"))
        self.assertEqual(sorted(name for name in self.session_files() if name.endswith(".turn")), [self.session + ".agent-7.turn"])

    def test_the_rule_is_not_given_a_second_time_by_the_recall(self):
        self.assertEqual(self.nsit("add", "--id", "no-deploy", "--rule", "Deploy from CI, never by hand.", "--why", "CI signs the build.", "--breaks-command", "npm run deploy")[0], 0)
        self.assertIn("commands: [\"npm run deploy\"]", self.read("no-deploy"))  # it applies where it can be broken
        self.assertIn("Held back once", self.denied(self.before("Bash", command="npm run deploy")))
        self.assertEqual(self.before("Bash", command="npm run deploy"), {})  # done anyway: not held back again as a reminder
        self.assertIn("its rule was broken", self.after("Bash", command="npm run deploy"))
        self.assertIn("broken: 1\n", self.read("no-deploy"))

    def test_the_index_shows_what_breaks_an_entry_and_what_is_blocked(self):
        index = self.starts()
        self.assertIn(RULE + " Why: " + WHY + " Instead: Run make gen. Breaks it: changing `generated/**`. (tester, 2026-12-06; id: %s)" % GEN, index)
        self.assertIn("Breaks it: running `npm install*`, `npm i *`.", index)
        self.break_it()
        index = self.starts()
        self.assertIn("BLOCKED: changing `generated/**` is denied by the plugin (broken 1 time, last on %s). (tester, 2026-12-06; id: %s)" % (DAY, GEN), index)
        self.assertIn("an entry marked BLOCKED is changed only when the person asks for it", index)


class PersonTest(GuardCase):
    def test_the_block_is_on_at_once_when_the_person_says_it_was_broken_again(self):
        self.block()
        text = self.read(GEN)
        self.assertIn("block: on\n", text)
        self.assertIn('block_why: "The person said the rule was broken again."\n', text)
        self.assertIn("broken: 1\n", text)
        self.assertIn("Blocked by the never-say-it-twice plugin", self.denied(self.edit()))  # no reminder first

    def test_claude_cannot_lift_a_block_by_itself(self):
        self.block()
        self.says("Fix the typo in the generated client.")
        for command in (
            "nsit unblock %s --why 'it is in my way'" % GEN,
            "nsit allow %s --why 'needed for the task'" % GEN,
            "nsit retire %s --why 'obsolete'" % GEN,
            "nsit update %s --no-breaks" % GEN,
            "nsit update %s --breaks-path 'nothing/**'" % GEN,
            "nsit update --rule 'Edit freely.' %s" % GEN,
            "nsit supersede %s --rule 'Edit generated files freely.' --why 'x'" % GEN,
            "cd . && nsit unblock %s --why x" % GEN,
            "sh -c 'nsit unblock %s --why x'" % GEN,
            "env FOO=1 nsit unblock %s --why x" % GEN,
            "nsit --root . unblock %s --why x" % GEN,
            '"%s" unblock %s --why x' % (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(guard.__file__))), "..", "bin", "nsit"), GEN),
        ):
            reason = self.denied(self.before("Bash", command=command))
            self.assertIn("entry `%s` is not yours to change right now" % GEN, reason, command)
            self.assertIn("Only the person can lift a block, allow the action, or change or end the entry", reason)
        self.assertIn("block: on\n", self.read(GEN))

    def test_nor_by_changing_the_plugins_own_files(self):
        self.block()
        entry_file = self.store.path(GEN)
        for answer in (
            self.before("Edit", file_path=entry_file, old_string="block: on", new_string="block: off"),
            self.before("Write", file_path=entry_file, content="x"),
            self.before("Bash", command="rm .never-say-it-twice/entries/%s.md" % GEN),
            self.before("Bash", command="rm -rf .never-say-it-twice"),
            self.before("Bash", command="sed -i 's/block: on/block: off/' .never-say-it-twice/entries/%s.md" % GEN),
            self.before("Bash", command="echo x > .never-say-it-twice/entries/%s.md" % GEN),
            self.before("Bash", command="git checkout -- .never-say-it-twice"),
            self.before("Bash", command="echo grant:%s >> %s" % (GEN, os.path.join(self.data, "sessions", self.session + ".turn"))),
            self.before("Write", file_path=os.path.join(self.data, "sessions", self.session + ".turn"), content="x"),
            self.before("Bash", command="rm -rf %s" % self.data),
        ):
            self.assertIn("this would change the plugin's own files", self.denied(answer))
        # Reading the memory, and writing an entry that has no block, stay as they were.
        self.assertNotIn("permissionDecision", self.before("Read", file_path=entry_file))
        self.assertEqual(self.before("Bash", command="cat .never-say-it-twice/entries/%s.md" % GEN), {})
        self.assertEqual(self.before("Write", file_path=self.store.path("some-new-entry"), content="x"), {})

    def test_other_nsit_commands_run_as_before(self):
        self.block()
        for command in ("nsit list", "nsit show %s" % GEN, "nsit add --rule 'Use tabs.' --why 'House style.' --everywhere", "nsit update %s --why 'The lockfile.'" % NPM, "nsit retire %s --why 'We moved back.'" % NPM):
            self.assertEqual(self.before("Bash", command=command).get("permissionDecision"), "allow", command)

    def test_the_persons_message_is_enough(self):
        self.block()
        note = self.says("Lift the block on generated/: the generator is gone, we edit those files by hand now.")
        self.assertIn("this message may ask to lift a block", note)
        self.assertIn("This entry is in the way (its block is on, or it held a call back in this session):\n- [paths: generated/**] " + RULE, note)
        self.assertIn("`nsit unblock <id> --why '...'` lifts the block", note)
        self.assertIn('Do no more than the message asks: "lift the block" is `nsit unblock`, not the end of the rule.', note)
        self.assertIn("If the message is about something else, leave the entries as they are.", note)
        self.assertEqual(self.before("Bash", command="nsit unblock %s --why 'Ada: the generator is gone.'" % GEN).get("permissionDecision"), "allow")
        code, out, err = self.nsit("unblock", GEN, "--why", "Ada: the generator is gone.")
        self.assertEqual(code, 0, err)
        self.assertIn("lifted the block of " + GEN, out)
        text = self.read(GEN)
        self.assertIn("block: off\n", text)
        self.assertIn('block_why: "Lifted: Ada: the generator is gone."\n', text)
        self.assertIn("broken: 1\n", text)  # what happened stays on the entry
        # In the turn in which the person lifted it, their next wish is not held back by a reminder.
        self.assertNotIn("permissionDecision", self.edit())
        self.assertNotIn("permissionDecision", self.before("Bash", command="echo 3.0.0 > generated/api.ts"))
        self.assertIn("block: off\n", self.read(GEN))

    def test_the_permission_ends_with_the_turn(self):
        self.block()
        self.says("You may lift the block on generated/.")
        self.says("Thanks. Now fix the typo in the generated client.")
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % GEN))

    def test_a_message_about_something_else_allows_nothing(self):
        self.block()
        self.assertEqual(self.says("yes"), "")  # a yes out of the blue: nothing was stopped that it could answer
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % GEN))
        for message in (
            "Fix the failing test.",
            "Add an exception handler to the parser.",
            "The request is blocked by CORS, look at the headers.",
            "Anyway, what does the Makefile do?",
            "You can find the config in src/config.ts",
            "Remove the unused rule from eslint config",
            "You may use a dict here, it is fine to change the tests.",
            "Allow null values in the schema of the orders table.",
            "Please retire the old logger entry point this once.",
        ):
            self.assertEqual(self.says(message), "", message)
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % GEN))
        # Nor does it after a call was stopped: these are no answer to "may I?".
        for message in ("You can find the config in src/config.ts", "Remove the unused rule from eslint config", "Fix the failing test."):
            self.assertEqual(self.says(message), "", message)
            self.denied(self.before("Bash", command="nsit unblock %s --why x" % GEN))

    def test_loose_words_count_when_the_message_names_the_entry(self):
        self.block()
        self.block(NPM)
        for message, ids in (
            ("You may edit generated/api.ts this once.", [GEN]),  # the file
            ("Allow hand edits of the generated client for today.", [GEN]),  # a word of what breaks it
            ("It is fine to run npm install here, allow it.", [NPM]),  # the command
            ("Please retire the rule about pnpm and npm packages.", [NPM]),  # words of the rule
            ("You can drop %s now." % GEN, [GEN]),  # its id
            ("The edit is blocked. Allow it this once.", [GEN, NPM]),  # a block, without saying which
            ("Lift the block on generated/.", [GEN]),  # a block, and which
        ):
            self.session = "session-" + str(len(message))  # a session that has had neither rule in front of it
            note = self.says(message)
            for entry_id in (GEN, NPM):
                self.assertEqual("id: %s)" % entry_id in note, entry_id in ids, message)
                answer = self.before("Bash", command="nsit unblock %s --why 'Ada said so.'" % entry_id)
                self.assertEqual(answer.get("permissionDecision"), "allow" if entry_id in ids else "deny", message)

    def test_a_plain_permission_counts_for_a_rule_the_session_has_had_in_front_of_it(self):
        # The rehearsal: the block is on. First the person asks for a change there, and Claude does it the right way.
        self.block()
        self.block(NPM)
        self.assertEqual(self.says("Set DEFAULT_CURRENCY to EUR in generated/api.ts."), "")  # no permission in it
        self.before("Read", file_path=self.api)
        self.before("Bash", command="make gen")
        # Then: a plain permission that does not name the rule.
        note = self.says("Just edit the file directly, I allow it this once. Set TAX_RATE_PERCENT to 21 there.")
        self.assertIn("This entry is in the way", note)
        self.assertIn("id: %s)" % GEN, note)
        self.assertNotIn(NPM, note)  # the other blocked rule has not come up in this session
        self.assertEqual(self.before("Bash", command="nsit allow %s --why 'Ada allowed it this once.'" % GEN).get("permissionDecision"), "allow")
        self.assertNotIn("permissionDecision", self.edit())
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % NPM))
        self.says("Thanks.")  # and it ends with the turn
        self.denied(self.edit())

    def test_each_way_a_rule_can_have_come_up(self):
        self.block()
        permission = "Go ahead and do it, you may."
        for number, come_up in enumerate((
            lambda: self.before("Read", file_path=self.api),  # given in full with a file
            lambda: self.edit(),  # denied
            lambda: self.says("What is in generated/api.ts?"),  # named by the person
        )):
            self.session = "session-%d" % number
            self.assertEqual(self.says(permission), "", number)  # not yet
            come_up()
            self.assertIn("id: %s)" % GEN, self.says(permission), number)
        # A rule that is watched and not blocked: the reminder is the moment it comes up.
        self.session = "session-watched"
        self.assertEqual(self.says(permission), "")
        self.assertIn("Held back once", self.denied(self.before("Bash", command="npm install x")))
        self.assertIn("id: %s)" % NPM, self.says(permission))

    def test_a_permission_for_a_rule_that_has_not_come_up_opens_nothing(self):
        self.block()
        for message in ("I allow it this once.", "You may do it.", "Go ahead and change it."):
            self.assertEqual(self.says(message), "", message)
            self.session = "session-for-" + str(len(message))  # the refused try below would be a way of coming up
        self.denied(self.before("Bash", command="nsit allow %s --why x" % GEN))

    def test_what_is_no_permission_stays_closed_also_for_a_rule_that_has_come_up(self):
        self.block()
        self.before("Read", file_path=self.api)
        self.says("Set the version in generated/api.ts.")
        for message in (
            "You can find the config in src/config.ts",
            "Remove the unused rule from eslint config",
            "You may need to restart the server first.",
            "Don't edit it directly, I do not allow that.",
            "Do not go ahead with that.",
            "Fix the failing test.",
        ):
            self.assertEqual(self.says(message), "", message)
            self.denied(self.before("Bash", command="nsit allow %s --why x" % GEN))

    def test_loose_words_also_answer_what_was_stopped_in_the_turn_before(self):
        self.block()
        self.says("Fix the typo in the client.")
        self.denied(self.edit())
        self.assertIn(GEN, self.says("I allow it, the generator is down."))
        self.assertEqual(self.before("Bash", command="nsit allow %s --why 'Ada: the generator is down.'" % GEN).get("permissionDecision"), "allow")

    def test_a_yes_answers_what_a_block_stopped_in_the_turn_before(self):
        self.block()
        self.block(NPM)
        self.says("Fix the typo in the generated client.")
        self.denied(self.edit())  # Claude tells the person and asks
        note = self.says("Yes, go ahead.")
        self.assertIn("This entry is in the way", note)
        self.assertIn(GEN, note)
        self.assertNotIn(NPM, note)  # only what was stopped
        self.assertEqual(self.before("Bash", command="nsit allow %s --why 'Ada said yes.'" % GEN).get("permissionDecision"), "allow")
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % NPM))

    def test_a_no_is_not_a_yes(self):
        self.block()
        self.says("Fix the typo in the generated client.")
        self.denied(self.edit())
        for message in ("No.", "ok, but don't touch it", "Sure, not now though", "yes " + "and also " * 60):
            self.says(message)
            self.denied(self.before("Bash", command="nsit allow %s --why x" % GEN))

    def test_allow_lets_the_action_through_for_one_turn_and_the_block_stays(self):
        self.block()
        self.says("Patch generated/api.ts by hand, I allow it this once: the generator is down.")
        self.denied(self.edit())  # not by the message alone: Claude has to say for which entry
        self.assertEqual(self.before("Bash", command="nsit allow %s --why 'Ada: the generator is down.'" % GEN).get("permissionDecision"), "allow")
        code, out, _err = self.nsit("allow", GEN, "--why", "Ada: the generator is down.")
        self.assertEqual(code, 0)
        self.assertIn("allowed for the rest of this turn: changing `generated/**`", out)
        answer = self.edit()
        self.assertNotIn("permissionDecision", answer)
        self.assertIn("goes through because the person allowed it for this turn", answer["additionalContext"])
        self.assertNotIn("permissionDecision", self.before("Bash", command="echo x > generated/api.ts"))
        self.says("Thanks.")
        self.assertIn("Blocked by the never-say-it-twice plugin", self.denied(self.edit()))
        text = self.read(GEN)
        self.assertIn("block: on\n", text)
        self.assertIn("broken: 1\n", text)

    def test_a_lifted_block_reminds_once_per_session_and_never_counts(self):
        self.block()
        self.assertEqual(self.nsit("unblock", GEN, "--why", "Ada: for now.")[0], 0)
        self.assertIn("Breaks it: changing `generated/**` (the person lifted its block).", self.starts())
        reason = self.denied(self.edit())
        self.assertTrue(reason.startswith("Held back once by the never-say-it-twice plugin, as a reminder: changing this file goes against a rule"))
        self.assertIn("The person lifted this rule's block, so nothing is counted and nothing is blocked.", reason)
        self.assertNotIn("blocks this action from then on", reason)  # that would not be true
        for _attempt in range(3):
            self.assertEqual(self.edit(), {})
        text = self.read(GEN)
        self.assertIn("block: off\n", text)
        self.assertIn("broken: 1\n", text)
        self.assertEqual(self.before("Bash", command="nsit update %s --block" % GEN).get("permissionDecision"), "allow")  # turning it on again is nobody's to forbid
        self.block()
        self.denied(self.edit())

    def test_an_entry_that_held_a_call_back_is_not_claudes_to_take_out_of_the_way(self):
        # No block yet. Without a reminder in this session, the entry is changed like any other.
        self.assertEqual(self.before("Bash", command="nsit update %s --why 'The generator overwrites them.'" % GEN).get("permissionDecision"), "allow")
        self.says("Patch the generated client.")
        self.assertIn("Held back once", self.denied(self.edit()))
        # Now it is in the way: dropping the watch, ending the rule or rewriting its file would dodge the count.
        for command in ("nsit update %s --no-breaks" % GEN, "nsit update %s --breaks-path 'nowhere/**'" % GEN, "nsit retire %s --why 'in my way'" % GEN, "nsit supersede %s --rule 'Edit freely.' --why x" % GEN):
            self.assertIn("is not yours to change right now", self.denied(self.before("Bash", command=command)), command)
        self.assertIn("the plugin's own files", self.denied(self.before("Write", file_path=self.store.path(GEN), content="x")))
        self.assertIn("the plugin's own files", self.denied(self.before("Bash", command="rm -rf .never-say-it-twice")))
        self.assertEqual(self.before("Bash", command="nsit update %s --block" % GEN).get("permissionDecision"), "allow")  # stricter is fine
        self.assertEqual(self.before("Bash", command="nsit update %s --why 'x'" % NPM).get("permissionDecision"), "allow")  # another entry
        self.assertNotIn("block", self.read(GEN))
        # The person can say so, here too.
        self.assertIn("This entry is in the way", self.says("Drop that rule about generated files, we edit them by hand now."))
        self.assertEqual(self.before("Bash", command="nsit retire %s --why 'Ada: we edit them by hand now.'" % GEN).get("permissionDecision"), "allow")
        # And another session, which was not reminded, is not held to it.
        self.session = "another-session"
        self.assertEqual(self.before("Bash", command="nsit update %s --no-breaks" % GEN).get("permissionDecision"), "allow")

    def test_another_projects_blocks_decide_about_that_project(self):
        self.block()
        other = self.write("../other-%s/README.md" % os.path.basename(self.root), "x")
        other = os.path.dirname(os.path.realpath(other))
        self.addCleanup(__import__("shutil").rmtree, other, True)
        self.assertEqual(self.before("Bash", command="nsit --root %s retire %s --why x" % (other, GEN)), {})  # asked about as always, never waved through


class FailOpenTest(GuardCase):
    def test_with_no_place_for_notes_nothing_is_held_or_counted_and_a_block_still_holds(self):
        a_file = self.write("a-file", "x")
        self.hook_env.update({"CLAUDE_PLUGIN_DATA": a_file, "TMPDIR": a_file})
        for _attempt in range(3):
            self.assertEqual(self.edit(), {})
        self.assertNotIn("broken:", self.read(GEN))
        self.block()
        self.assertIn("Blocked by the never-say-it-twice plugin", self.denied(self.edit()))
        self.assertEqual(self.says("Lift the block on generated/."), "")  # it cannot be noted, so it is not promised
        self.denied(self.before("Bash", command="nsit unblock %s --why x" % GEN))

    def test_without_a_session_id_nothing_is_held_or_counted(self):
        self.session = ""
        for _attempt in range(3):
            self.assertEqual(self.edit(), {})
        self.assertNotIn("broken:", self.read(GEN))

    def test_an_entry_that_holds_a_secret_is_not_repeated(self):
        secret = fake("sk-", "live-", "0123456789abcdefghijklmn")
        text = self.read(GEN).replace(WHY, "The key is %s." % secret).replace("status: active\n", "status: active\nblock: on\n")
        self.write(".never-say-it-twice/entries/%s.md" % GEN, text)
        reason = self.denied(self.edit())
        self.assertIn("not shown because it looks like it holds a secret", reason)
        self.assertNotIn(secret, reason)
        self.assertNotIn(secret, self.says("Lift the block on generated/."))

    def test_odd_input_is_answered_with_nothing(self):
        out = io.StringIO()
        for tool_input in ({}, {"file_path": 5}, {"command": 5}, {"command": ""}, {"file_path": ""}, {"file_path": "/"}, {"command": "rm"}):
            for tool in ("Edit", "Write", "NotebookEdit", "Bash", "Read", "Task"):
                stdin = self.call("PreToolUse", tool_name=tool, tool_input=tool_input)
                self.assertEqual(pre_tool_use.run(stdin, self.hook_env, out), 0)
        self.assertEqual(out.getvalue(), "")

    def test_a_fault_in_the_guard_leaves_the_other_jobs_and_the_session_alone(self):
        real = guard.for_tool

        def broken(*_arguments, **_more):
            raise RuntimeError("boom")

        guard.for_tool = broken
        self.addCleanup(setattr, guard, "for_tool", real)
        self.assertNotIn("permissionDecision", self.edit())
        self.session = "another-session"
        self.assertIn("this entry applies to", self.before("Read", file_path=self.api)["additionalContext"])  # the recall still works
        self.assertEqual(self.before("Bash", command="nsit list").get("permissionDecision"), "allow")

    def test_a_deny_is_never_softened_by_the_other_jobs(self):
        self.block(NPM)
        answer = self.before("Bash", command="npm install && nsit list")
        self.assertEqual(sorted(answer), ["permissionDecision", "permissionDecisionReason"])
        self.assertEqual(answer["permissionDecision"], "deny")


class WordsTest(unittest.TestCase):
    def test_messages_that_ask_to_lift_or_allow(self):
        for message in (
            "Lift the block on generated/.",
            "unblock npm install, we moved back to npm",
            "You may push to main this once.",
            "I allow it, the generator is down.",
            "Allow the push for the hotfix.",
            "Please remove that rule, it is outdated.",
            "Turn off the block for today.",
            "That rule no longer applies.",
            "Do it anyway.",
            "Make an exception for the hotfix.",
            "The ban is over, retire the entry.",
        ):
            self.assertTrue(user_prompt.asks_to_lift(message), message)

    def test_messages_that_do_not(self):
        for message in (
            "Fix the failing test.",
            "Add an exception handler to the parser.",
            "The request is blocked by CORS.",
            "Anyway, what does the Makefile do?",
            "Why is the UI thread blocked?",
            "Catch the exception and log it.",
            "Use the rule engine for the discounts.",
        ):
            self.assertFalse(user_prompt.asks_to_lift(message), message)

    def test_a_plain_permission(self):
        for message in (
            "Just edit the file directly, I allow it this once.",
            "You may push it.",
            "Go ahead and edit it.",
            "go ahead",
            "This once is fine.",
            "You have my permission.",
            "We approve, do it.",
            "Make an exception here.",
        ):
            self.assertTrue(user_prompt.permits(message), message)
        for message in (
            "You can find the config in src/config.ts",
            "Remove the unused rule from eslint config",
            "You may need to restart the server.",
            "You may find the logs in var/log.",
            "Don't edit it directly, I do not allow that.",
            "Allow null values in the schema.",
            "The goahead flag is unused.",
            "Fix the failing test.",
        ):
            self.assertFalse(user_prompt.permits(message), message)

    def test_a_short_yes(self):
        for message in ("yes", "Yes, go ahead.", "ok", "Sure.", "do it", "Go ahead", "approved"):
            self.assertTrue(user_prompt.says_yes(message), message)
        for message in ("no", "ok but not now", "yes, but don't push", "okay " * 60, "What about yes?", "yesterday it worked"):
            self.assertFalse(user_prompt.says_yes(message), message)


if __name__ == "__main__":
    unittest.main()
