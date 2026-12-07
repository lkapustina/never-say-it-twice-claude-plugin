"""What a session was already given: kept outside the project, ids only."""
import os
import stat
import time
import unittest

from helpers import HookCase

from nsit import shown
from nsit.store import STORE_DIR


class FolderTest(HookCase):
    def test_the_plugins_data_folder_is_used_when_claude_code_names_one(self):
        self.assertEqual(shown.folder(self.hook_env), os.path.join(self.data, "sessions"))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.data, "sessions")).st_mode), 0o700)

    def test_otherwise_a_folder_of_the_users_own_under_the_temporary_folder(self):
        where = shown.folder({"TMPDIR": self.data})
        self.assertTrue(where.startswith(os.path.join(self.data, "never-say-it-twice-")))
        self.assertTrue(where.endswith(os.sep + "sessions"))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(where)).st_mode), 0o700)

    def test_never_inside_the_memory_folder(self):
        inside = os.path.join(self.root, STORE_DIR, "data")
        where = shown.folder({"CLAUDE_PLUGIN_DATA": inside, "TMPDIR": self.data})
        self.assertTrue(where.startswith(self.data))
        self.assertFalse(os.path.exists(inside))
        self.assertIsNone(shown.folder({"CLAUDE_PLUGIN_DATA": inside, "TMPDIR": inside}))

    def test_a_place_that_is_not_a_real_folder_is_not_used(self):
        a_file = self.write("a-file", "x")
        self.assertIsNone(shown.folder({"CLAUDE_PLUGIN_DATA": a_file, "TMPDIR": a_file}))
        link = os.path.join(self.data, "sessions")
        os.symlink(self.root, link)  # someone else's folder behind our name
        self.assertIsNone(shown.folder({"CLAUDE_PLUGIN_DATA": self.data, "TMPDIR": a_file}))

    @unittest.skipIf(hasattr(os, "getuid") and os.getuid() == 0, "root can write anywhere")
    def test_a_folder_that_cannot_be_written_is_not_used(self):
        os.makedirs(os.path.join(self.data, "sessions"))
        os.chmod(os.path.join(self.data, "sessions"), 0o500)
        self.addCleanup(os.chmod, os.path.join(self.data, "sessions"), 0o700)
        self.assertIsNone(shown.folder({"CLAUDE_PLUGIN_DATA": self.data, "TMPDIR": self.write("a-file", "x")}))


class ShownTest(HookCase):
    def test_ids_are_kept_per_session(self):
        first = shown.Shown(self.hook_env, "session-1")
        self.assertTrue(first.usable)
        self.assertEqual(first.ids(), set())
        self.assertTrue(first.add(["use-pnpm"]))
        self.assertTrue(first.add(["leave-pricing-alone", "use-pnpm"]))
        self.assertEqual(shown.Shown(self.hook_env, "session-1").ids(), {"use-pnpm", "leave-pricing-alone"})
        self.assertEqual(shown.Shown(self.hook_env, "session-2").ids(), set())
        self.assertEqual(shown.Shown(self.hook_env, "session-1", "agent-7").ids(), set())  # a subagent has its own list

    def test_the_files_hold_ids_and_nothing_else(self):
        state = shown.Shown(self.hook_env, "session-1")
        state.add(["use-pnpm", "not an id", "../../etc/passwd", "leave-pricing-alone"])
        folder = os.path.join(self.data, "sessions")
        self.assertEqual(sorted(os.listdir(folder)), ["session-1.ids", "session-1.last"])
        with open(state.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "use-pnpm\nleave-pricing-alone\n")
        with open(os.path.join(folder, "session-1.last"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "leave-pricing-alone\nuse-pnpm\n")
        for name in os.listdir(folder):
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(folder, name)).st_mode), 0o600)
        with open(state.path, "a", encoding="utf-8") as handle:
            handle.write("Something Else\n\n")
        self.assertEqual(state.ids(), {"use-pnpm", "leave-pricing-alone"})

    def test_the_session_id_never_leaves_the_folder(self):
        state = shown.Shown(self.hook_env, "../../../../tmp/evil")
        self.assertEqual(os.path.dirname(state.path), os.path.join(self.data, "sessions"))
        self.assertFalse(shown.Shown(self.hook_env, "").usable)
        self.assertFalse(shown.Shown(self.hook_env, None).usable)
        self.assertFalse(shown.Shown(self.hook_env, 5).usable)
        self.assertFalse(shown.Shown(self.hook_env, "").add(["use-pnpm"]))

    def test_what_was_given_a_moment_ago_is_known_for_a_moment(self):
        state = shown.Shown(self.hook_env, "session-1")
        self.assertEqual(state.just_given(), set())
        state.add(["use-pnpm"])
        state.add(["leave-pricing-alone"])
        self.assertEqual(state.just_given(), {"use-pnpm", "leave-pricing-alone"})
        self.assertEqual(state.just_given(now=time.time() + shown.MOMENT_SECONDS + 1), set())
        self.assertEqual(shown.Shown(self.hook_env, "session-2").just_given(), set())
        os.utime(os.path.join(self.data, "sessions", "session-1.last"), (1, 1))
        state.add(["freeze-api"])
        self.assertEqual(state.just_given(), {"freeze-api"})
        self.assertEqual(state.ids(), {"use-pnpm", "leave-pricing-alone", "freeze-api"})

    def test_forget_starts_one_sessions_list_again(self):
        for session, agent in (("session-1", ""), ("session-1", "agent-7"), ("session-10", ""), ("session-2", "")):
            shown.Shown(self.hook_env, session, agent).add(["use-pnpm"])
        shown.forget(self.hook_env, "session-1")
        self.assertEqual(
            sorted(os.listdir(os.path.join(self.data, "sessions"))),
            ["session-10.ids", "session-10.last", "session-2.ids", "session-2.last"],
        )
        shown.forget(self.hook_env, "")  # nothing to do, nothing breaks
        shown.forget(self.hook_env, "no-such-session")

    def test_sweep_removes_the_files_of_sessions_long_gone(self):
        old, new = shown.Shown(self.hook_env, "old"), shown.Shown(self.hook_env, "new")
        old.add(["use-pnpm"])
        new.add(["use-pnpm"])
        keep = os.path.join(self.data, "sessions", "notes.txt")
        open(keep, "w").close()
        long_ago = time.time() - shown.KEEP_SECONDS - 60
        for path in (old.path, old.path[:-4] + ".last", keep):
            os.utime(path, (long_ago, long_ago))
        shown.sweep(self.hook_env)
        self.assertEqual(sorted(os.listdir(os.path.join(self.data, "sessions"))), ["new.ids", "new.last", "notes.txt"])


if __name__ == "__main__":
    unittest.main()
