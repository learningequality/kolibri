import datetime

from django.test import SimpleTestCase

from kolibri.core.utils.csv import get_csv_export_filepath
from kolibri.core.utils.csv import sanitize
from kolibri.core.utils.csv import sanitize_facility_name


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


class SanitizeFacilityNameTestCase(SimpleTestCase):
    def test_removes_path_separators_and_parent_references(self):
        for value in ("../../x", "..\\..\\x", "/x/", "..", "a/../b"):
            with self.subTest(value=value):
                result = sanitize_facility_name(value)
                self.assertNotIn("/", result)
                self.assertNotIn("\\", result)
                self.assertNotIn("..", result)
                self.assertTrue(result)

    def test_keeps_readable_characters(self):
        for value in ("शाला", "Semi; colon", "Two words", "Ünïcode name"):
            with self.subTest(value=value):
                self.assertEqual(sanitize_facility_name(value), value)

    def test_removes_control_characters(self):
        self.assertEqual(sanitize_facility_name("Line\nBreak"), "LineBreak")
        self.assertEqual(sanitize_facility_name("Tab\tName"), "TabName")
        self.assertEqual(sanitize_facility_name("Null\x00Name"), "NullName")

    def test_falls_back_when_nothing_is_left(self):
        for value in ("", "..", " / ", "\n", "...", None):
            with self.subTest(value=value):
                self.assertEqual(sanitize_facility_name(value), "facility")


class GetCSVExportFilepathTestCase(SimpleTestCase):
    def test_user_export_path(self):
        self.assertEqual(
            get_csv_export_filepath("My Facility", "abcd-1234", "user"),
            "log_export/My Facility_abcd_users.csv",
        )

    def test_session_export_path_with_dates(self):
        self.assertEqual(
            get_csv_export_filepath(
                "My Facility",
                "abcd-1234",
                "session",
                "2023-03-05T00:00:00",
                datetime.date(2023, 3, 10),
            ),
            "log_export/My Facility_abcd_content_session_logs_from_"
            "2023-03-05_to_2023-03-10.csv",
        )

    def test_missing_dates_are_empty(self):
        self.assertEqual(
            get_csv_export_filepath("My Facility", "abcd-1234", "summary"),
            "log_export/My Facility_abcd_content_summary_logs_from__to_.csv",
        )

    def test_path_stays_in_export_directory(self):
        filepath = get_csv_export_filepath("../../x", "abcd-1234", "user")
        self.assertEqual(filepath, "log_export/x_abcd_users.csv")
        self.assertEqual(filepath.count("/"), 1)
        self.assertNotIn("..", filepath)

    def test_non_ascii_name_is_kept(self):
        self.assertEqual(
            get_csv_export_filepath("शाला", "abcd-1234", "user"),
            "log_export/शाला_abcd_users.csv",
        )
