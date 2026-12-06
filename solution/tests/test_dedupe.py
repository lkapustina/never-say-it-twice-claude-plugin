import unittest

import helpers  # noqa: F401  (puts lib/ on the path)

from nsit import dedupe


class SameTest(unittest.TestCase):
    def test_case_and_punctuation_do_not_matter(self):
        self.assertTrue(dedupe.same("Use pnpm, not npm.", "use pnpm not NPM"))
        self.assertTrue(dedupe.same("Don't push on Fridays", "Dont push on fridays!"))

    def test_different_words_are_different(self):
        self.assertFalse(dedupe.same("Use pnpm", "Use npm"))


class AlikeTest(unittest.TestCase):
    PAIRS = [
        ("Run the tests with pnpm test, never npm test.", "Run tests with npm test"),
        ("Leave the pricing page alone until the redesign is merged", "Don't touch the pricing page until redesign merges"),
        ("Use pnpm", "Use pnpm instead of npm"),
        ("Money amounts are integer cents", "All money amounts must be stored as integer cents, never floats"),
    ]
    APART = [
        ("Use tabs in Makefiles", "Use spaces in Python files"),
        ("Never commit directly to main", "Always commit with a ticket number"),
        ("Money amounts are integer cents", "API responses use snake_case keys"),
        ("Deploys go out on Tuesdays only", "Run the linter before every commit"),
        ("Use pnpm", "Use Node 20"),
    ]

    def test_near_repeats_are_caught(self):
        for first, second in self.PAIRS:
            self.assertTrue(dedupe.alike(first, second), (first, second))
            self.assertTrue(dedupe.alike(second, first), (second, first))

    def test_different_rules_are_left_alone(self):
        for first, second in self.APART:
            self.assertFalse(dedupe.alike(first, second), (first, second))

    def test_a_rule_is_alike_itself(self):
        self.assertTrue(dedupe.alike("Use pnpm", "use pnpm."))


class RelatedTest(unittest.TestCase):
    def test_same_subject(self):
        self.assertTrue(dedupe.related("Deploys go out on Tuesdays only", "Deploy on Thursdays"))
        self.assertFalse(dedupe.related("Deploys go out on Tuesdays only", "Use tabs in Makefiles"))


class TokensTest(unittest.TestCase):
    def test_word_forms_count_as_one(self):
        self.assertEqual(dedupe.tokens("merged merges merge"), frozenset(["merg"]))
        self.assertEqual(dedupe.tokens("pages page files file tests test"), frozenset(["pag", "fil", "test"]))

    def test_a_rule_of_only_small_words_still_has_tokens(self):
        self.assertTrue(dedupe.tokens("do not use it"))

    def test_other_alphabets_count(self):
        self.assertTrue(dedupe.alike("Тесты запускаем через pnpm", "тесты запускаем через pnpm!"))


if __name__ == "__main__":
    unittest.main()
