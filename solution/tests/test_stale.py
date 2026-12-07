"""Entries whose paths match no file any more, and paths CLAUDE.md names that are gone."""
import os
import shutil
import unittest

from helpers import GitCase, ProjectCase

from nsit import stale
from nsit.store import Entry

CLAUDE_MD = """# Project

The API lives in `src/api/`. Start with `src/api/users.js` and [the guide](docs/guide.md#setup).
Run `./scripts/build.sh` before a release, and/or read https://example.com/docs/a.md.
Formatting helpers are in src/web/format.js:12. Imports: @docs/guide.md
Packages: `@scope/pkg`, owner/repo, application/json. Dates like 12/06/2026 are fine.
"""


def entry(entry_id, *paths, **fields):
    values = dict(id=entry_id, rule="Rule of %s." % entry_id, why="W.", who="Ada", when="2026-12-01", source="chat", paths=list(paths))
    values.update(fields)
    return Entry(**values)


class UnmatchedTest(ProjectCase):
    def setUp(self):
        ProjectCase.setUp(self)
        for relative in ("src/api/users.js", "db/migrations/001.sql", "docs/guide.md", "node_modules/pkg/schema.graphql", "Makefile"):
            self.write(relative, "x\n")

    def test_paths_that_match_a_file_or_a_folder(self):
        patterns = ["src/api/**", "src/api", "./src/api/", "src/api/users.js", "*.sql", "migrations", "migrations/", "docs/*.md", "src/*/users.js", "Makefile", "**", "node_modules"]
        self.assertEqual(stale.unmatched(patterns, self.root), [])

    def test_paths_that_match_nothing(self):
        patterns = ["src/http/**", "src/api/orders.js", "*.proto", "legacy", "docs/*.txt", "src/*/handlers/**"]
        self.assertEqual(sorted(stale.unmatched(patterns + ["src/api/**"], self.root)), sorted(patterns))

    def test_other_peoples_code_is_not_a_match(self):
        self.assertEqual(stale.unmatched(["*.graphql"], self.root), ["*.graphql"])

    def test_a_project_too_large_to_walk_counts_as_matching(self):
        self.assertEqual(stale.unmatched(["*.proto", "src/http/**"], self.root, most=1), ["src/http/**"])
        self.assertEqual(stale.unmatched(["*.proto"], self.root, seconds=-1), [])

    def test_a_pattern_that_is_no_pattern_is_left_alone(self):
        self.assertEqual(stale.unmatched(["", "  ", "/"], self.root), [])


class NamedPathsTest(unittest.TestCase):
    def test_the_paths_a_claude_md_names(self):
        self.assertEqual(
            stale.named_paths(CLAUDE_MD),
            [
                ("src/api", True),
                ("src/api/users.js", True),
                ("docs/guide.md", True),
                ("scripts/build.sh", True),
                ("and/or", False),
                ("src/web/format.js", True),
                ("scope/pkg", False),
                ("owner/repo", False),
                ("application/json", False),
            ],
        )

    def test_what_is_not_a_path_inside_the_project(self):
        for text in ("see /etc/hosts", "~/.claude/CLAUDE.md", "../other/file.md", "https://example.com/a/b.md", "`npm test`", "a.b.c", "50%/50%", "<name>/index.ts"):
            self.assertEqual(stale.named_paths(text), [], text)


class LookTest(GitCase):
    def setUp(self):
        GitCase.setUp(self)
        self.write("CLAUDE.md", CLAUDE_MD)
        self.commit("claude.md")
        self.entries = [entry("api-rule", "src/api/**"), entry("web-rule", "src/web/**"), entry("docs-rule", "docs/guide.md", "*.sql")]

    def look(self, entries=None):
        outdated, gone = stale.look(self.entries if entries is None else entries, self.root, self.hook_env)
        return (
            [(one.id, [(finding.path, finding.was_there, finding.moved_to) for finding in findings]) for one, findings in outdated],
            [(name, finding.path, finding.moved_to) for name, finding in gone],
        )

    def test_nothing_is_stale_while_the_files_are_there(self):
        self.entries[2].paths_to_come = ["*.sql"]
        self.assertEqual(self.look(), ([], []))

    def test_a_folder_renamed_with_git_mv_and_committed(self):
        self.git("mv", "src/api", "src/http")
        self.commit("rename api to http")
        outdated, gone = self.look(self.entries[:2])
        self.assertEqual(outdated, [("api-rule", [("src/api/**", True, ["src/http"])])])
        self.assertEqual(gone, [("CLAUDE.md", "src/api", ["src/http"]), ("CLAUDE.md", "src/api/users.js", ["src/http/users.js"])])

    def test_a_folder_renamed_with_git_mv_and_not_committed_yet(self):
        self.git("mv", "src/api", "src/http")
        outdated, gone = self.look(self.entries[:2])
        self.assertEqual(outdated, [("api-rule", [("src/api/**", True, ["src/http"])])])
        self.assertEqual([path for _name, path, _moved in gone], ["src/api", "src/api/users.js"])

    def test_a_file_renamed(self):
        self.git("mv", "docs/guide.md", "docs/handbook.md")
        self.commit("rename the guide")
        self.entries[2].paths = ["docs/guide.md"]
        outdated, gone = self.look()
        self.assertEqual(outdated, [("docs-rule", [("docs/guide.md", True, ["docs/handbook.md"])])])
        self.assertEqual(gone, [("CLAUDE.md", "docs/guide.md", ["docs/handbook.md"])])

    def test_files_that_were_deleted(self):
        self.git("rm", "-q", "-r", "src/api")
        self.commit("drop the api")
        outdated, gone = self.look(self.entries[:1])
        self.assertEqual(outdated, [("api-rule", [("src/api/**", True, [])])])
        self.assertEqual(gone, [("CLAUDE.md", "src/api", []), ("CLAUDE.md", "src/api/users.js", [])])

    def test_a_folder_moved_without_git_is_gone_and_git_does_not_know_where_to(self):
        os.rename(os.path.join(self.root, "src", "api"), os.path.join(self.root, "src", "http"))
        outdated, _gone = self.look(self.entries[:1])
        self.assertEqual(outdated, [("api-rule", [("src/api/**", True, [])])])

    def test_a_path_that_git_never_had_is_reported_for_an_entry_and_not_for_claude_md(self):
        outdated, gone = self.look([entry("typo", "src/apii/**")])
        self.assertEqual(outdated, [("typo", [("src/apii/**", False, [])])])
        self.assertEqual(gone, [])  # scripts/build.sh, and/or, owner/repo: never there

    def test_files_yet_to_come_are_not_stale(self):
        self.assertEqual(self.look([entry("plugins", "src/plugins/**", paths_to_come=["src/plugins/**"])]), ([], []))

    def test_one_dead_path_among_live_ones_is_named(self):
        self.git("rm", "-q", "docs/guide.md")
        self.commit("drop the guide")
        outdated, _gone = self.look([entry("mixed", "src/api/**", "docs/guide.md")])
        self.assertEqual(outdated, [("mixed", [("docs/guide.md", True, [])])])

    def test_only_active_entries_with_paths(self):
        shutil.rmtree(os.path.join(self.root, "src", "api"))
        entries = [entry("ended", "src/api/**", status="retired"), entry("commands-only", commands=["npm test"])]
        self.assertEqual(self.look(entries)[0], [])

    def test_without_git_an_entry_is_still_found_and_nothing_is_said_about_where_it_went(self):
        self.git("mv", "src/api", "src/http")
        self.commit("rename api to http")
        self.hook_env["PATH"] = ""
        outdated, gone = self.look(self.entries[:1])
        self.assertEqual(outdated, [("api-rule", [("src/api/**", None, [])])])
        self.assertEqual([path for _name, path, _moved in gone], ["src/api", "src/api/users.js"])  # written like files, in a folder that is there


class LookWithoutARepositoryTest(ProjectCase):
    def test_a_plain_folder(self):
        self.write("src/web/format.js", "x\n")
        self.write("CLAUDE.md", CLAUDE_MD)
        outdated, gone = stale.look([entry("api-rule", "src/api/**"), entry("web-rule", "src/web/**")], self.root, self.env)
        self.assertEqual([(one.id, [finding.path for finding in findings]) for one, findings in outdated], [("api-rule", ["src/api/**"])])
        self.assertEqual([finding.path for _name, finding in gone], ["src/api", "src/api/users.js"])
        self.assertEqual(outdated[0][1][0].text(), "`src/api/**`")

    def test_no_claude_md_and_no_entries(self):
        self.assertEqual(stale.look([], self.root, self.env), ([], []))


class WordingTest(unittest.TestCase):
    def test_a_finding_names_the_new_place(self):
        finding = stale.Finding("src/api/**")
        finding.moved_to = ["src/http"]
        self.assertEqual(finding.text(), "`src/api/**` (git shows it moved to `src/http`)")
        finding = stale.Finding("src/apii/**")
        self.assertEqual(finding.text(), "`src/apii/**`")
        finding.was_there = False
        self.assertEqual(finding.text(), "`src/apii/**` (git has never had a file there)")


if __name__ == "__main__":
    unittest.main()
