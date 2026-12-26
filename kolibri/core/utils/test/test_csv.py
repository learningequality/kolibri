from django.test import SimpleTestCase

from kolibri.core.auth.models import Facility
from kolibri.core.utils.csv import get_csv_export_filename
from kolibri.core.utils.csv import sanitize
from kolibri.core.utils.csv import sanitize_for_filename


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


class SanitizeForFilenameTestCase(SimpleTestCase):
    def test_removes_unsafe_characters(self):
        for value, expected in (
            ("../../x", "x"),
            ("..\\..\\x", "x"),
            ("./.x", "x"),
            ("North/South", "NorthSouth"),
            ("C:x", "Cx"),
            ("Line\r\nbreak\x00\x7f\x85", "Linebreak"),
        ):
            with self.subTest(value=value):
                self.assertEqual(sanitize_for_filename(value), expected)

    def test_keeps_readable_names(self):
        for value in ("शाला", "École", "Semi; colon", "Two words", "St. Mary's #2"):
            with self.subTest(value=value):
                self.assertEqual(sanitize_for_filename(value), value)


class GetCSVExportFilenameTestCase(SimpleTestCase):
    def setUp(self):
        self.facility = Facility(id="abcdef", name="../../My school")

    def test_user(self):
        self.assertEqual(
            get_csv_export_filename("user", self.facility),
            "log_export/My school_abcd_users.csv",
        )

    def test_logs(self):
        for log_type in ("session", "summary"):
            with self.subTest(log_type=log_type):
                self.assertEqual(
                    get_csv_export_filename(
                        log_type,
                        self.facility,
                        "2026-12-01T00:00:00",
                        "2026-12-15",
                    ),
                    f"log_export/My school_abcd_content_{log_type}_logs_from_2026-12-01_to_2026-12-15.csv",
                )
