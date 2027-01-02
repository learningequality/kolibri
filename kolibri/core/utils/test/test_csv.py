from django.test import SimpleTestCase

from kolibri.core.utils.csv import sanitize
from kolibri.core.utils.csv import unsanitize


class SanitizeTestCase(SimpleTestCase):
    def test_escapes_leading_formula_characters(self):
        for value in ("=1+1", "+1+1", "-1+1", "@SUM(A1)", "%1", "\t=1+1", "\r=2+2"):
            with self.subTest(value=value):
                self.assertEqual(sanitize(value), "'" + value)

    def test_escapes_pipe_in_escaped_value(self):
        self.assertEqual(sanitize("=cmd|' /C calc'!A0"), "'=cmd\\|' /C calc'!A0")

    def test_leaves_plain_values_unchanged(self):
        for value in ("learner", "a=1", "a\tb", "", "-12", "-1,000.5"):
            with self.subTest(value=value):
                self.assertEqual(sanitize(value), value)

    def test_leaves_numbers_and_none_unchanged(self):
        for value in (None, 0, -1, 1.5):
            with self.subTest(value=value):
                self.assertEqual(sanitize(value), value)

    def test_prefixes_values_starting_with_apostrophe(self):
        self.assertEqual(sanitize("'Bob"), "''Bob")
        self.assertEqual(sanitize("'"), "''")


class UnsanitizeTestCase(SimpleTestCase):
    def test_removes_one_leading_apostrophe(self):
        self.assertEqual(unsanitize("'-Bob-"), "-Bob-")
        self.assertEqual(unsanitize("''Bob"), "'Bob")

    def test_restores_escaped_pipes_in_prefixed_values(self):
        self.assertEqual(unsanitize("'=cmd\\|' /C calc'!A0"), "=cmd|' /C calc'!A0")

    def test_leaves_unprefixed_values_unchanged(self):
        for value in ("learner", "-12", "a\\|b", "", "a'b"):
            with self.subTest(value=value):
                self.assertEqual(unsanitize(value), value)

    def test_leaves_non_strings_unchanged(self):
        for value in (None, 0, ["'a"]):
            with self.subTest(value=value):
                self.assertEqual(unsanitize(value), value)


class SanitizeRoundTripTestCase(SimpleTestCase):
    def test_unsanitize_reverses_sanitize(self):
        for value in (
            "=A",
            "+A",
            "-A",
            "@A",
            "|A",
            "%A",
            "\tA",
            "\rA",
            "'A",
            "''A",
            "'",
            "-Bob-",
            "|a|b",
            "'a|b",
            "=cmd|' /C calc'!A0",
            "\\|a\\|b",
            "-12",
            "plain",
            "a|b",
            "",
        ):
            with self.subTest(value=value):
                self.assertEqual(unsanitize(sanitize(value)), value)
