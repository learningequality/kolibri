import ast
import csv
import tempfile
from pathlib import Path
from uuid import UUID
from uuid import uuid4

import pytest
from django.contrib.auth import authenticate
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.test import override_settings
from django.test import TestCase
from django.utils import timezone
from django.utils import translation
from morango.models import DeletedModels

from kolibri.core.auth.constants import demographics
from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.errors import BulkUserImportError
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import FacilityUser
from kolibri.core.test.helpers import lower_sqlite_variable_limit
from kolibri.core.utils.csv import open_csv_for_reading
from kolibri.core.utils.csv import open_csv_for_writing

from ..utils import bulk_import as b
from ..utils.bulk_export import labels
from .helpers import create_dummy_facility_data
from .helpers import enable_picture_password
from .test_api import FacilityUserFactory

CLASSROOMS = 2
VARIABLE_LIMIT = 40

# validators


def test_number_range_validator():
    check = b.number_range(1900, 2050, allow_null=False)
    with pytest.raises(ValueError):
        check(3)
    with pytest.raises(ValueError):
        check(None)
    with pytest.raises(ValueError):
        check(2051)

    check = b.number_range(1900, 2050, allow_null=True)
    assert check("1969") is None
    assert check("2050") is None
    assert check(None) is None


def test_value_length_validator():
    check = b.value_length(4, allow_null=False)
    with pytest.raises(ValueError):
        assert check(None)

    check = b.value_length(4, allow_null=True)
    with pytest.raises(ValueError):
        check("Learning")
    assert check(None) is None
    assert check("ok") is None
    assert check("") is None

    with pytest.raises(ValueError):
        check("a,b,c,d,e,f")
    check = b.value_length(4, allow_null=False, multiple=True)
    with pytest.raises(ValueError):
        check("a,bbbbb,c,d")
    assert check("a,b,c,d,e,f,") is None


def test_enumeration_validator():
    check = b.enumeration("LEARNER", "ADMIN", "COACH")
    assert check("aDMin") is None
    with pytest.raises(ValueError):
        check("other")
    check = b.enumeration("kolibri")
    assert check("b") is None


def test_valid_name_validator():
    check = b.valid_name()
    assert check("bob123") is None
    with pytest.raises(ValueError):
        check("bob 123")

    check = b.valid_name(username=False)
    assert check("bob 123") is None
    with pytest.raises(ValueError):
        check("bob123-..")
    with pytest.raises(ValueError):
        check(None)

    check = b.valid_name(allow_null=True)
    check(None)


def test_not_empty():
    check = b.not_empty()
    assert check("hello") is None
    with pytest.raises(ValueError):
        check(None)
    with pytest.raises(ValueError):
        check("")


@override_settings(LANGUAGE_CODE="en")
class ImportTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.data = create_dummy_facility_data(
            classroom_count=CLASSROOMS, learnergroup_count=1
        )
        self.facility = self.data["facility"]

        _, self.filename = tempfile.mkstemp(suffix=".csv")

        call_command(
            "bulkexportusers",
            output_file=self.filename,
            overwrite=True,
            facility=self.facility.id,
        )

        FacilityUser.objects.all().delete()
        Classroom.objects.all().delete()

    def create_csv(self, filename, rows, remove_uuid=False):
        header_labels = list(labels.values())

        with open_csv_for_writing(local_filepath=filename) as f:
            writer = csv.writer(f)
            writer.writerow(header_labels)
            for item in rows:
                if remove_uuid:
                    rows[0] = None
                writer.writerow(item)

    def import_exported_csv(self):
        # Replace asterisk in passwords to be able to import it
        # Remove UUID so new users are created
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        rows = []
        with open_csv_for_reading(local_filepath=self.filename) as source:
            reader = csv.reader(source, strict=True)
            for row in reader:
                row[0] = None
                if row[2] == "*":
                    row[2] = "temp_password"
                rows.append(row)
        self.create_csv(new_filename, rows[1:])  # remove header
        # import exported csv
        call_command("bulkimportusers", new_filename, facility=self.facility.id)
        current_classes = Classroom.objects.filter(parent_id=self.facility).all()
        for classroom in current_classes:
            assert len(classroom.get_members()) == CLASSROOMS
            assert len(classroom.get_coaches()) == 1

    def test_export_then_import_keeps_values_starting_with_special_characters(self):
        values = ["=A", "+A", "-A", "@A", "|A", "%A", "'A", "-Bob-", "a|b", "|a|b"]
        FacilityUser.all_objects.all().delete()
        Classroom.objects.all().delete()
        for index, value in enumerate(values):
            user = FacilityUser.objects.create(
                username=f"roundtrip{index}",
                full_name=value,
                id_number=value.upper(),
                facility=self.facility,
            )
            user.set_password("password")
            user.save()
            classroom = Classroom.objects.create(name=value, parent=self.facility)
            classroom.add_member(user)
        _, export_filename = tempfile.mkstemp(suffix=".csv")
        call_command(
            "bulkexportusers",
            output_file=export_filename,
            overwrite=True,
            facility=self.facility.id,
        )
        FacilityUser.all_objects.all().delete()
        Classroom.objects.all().delete()
        # Blank the UUID and replace the masked password so users are created again
        rows = []
        with open_csv_for_reading(local_filepath=export_filename) as source:
            for row in list(csv.reader(source, strict=True))[1:]:
                row[0] = None
                row[2] = "temp_password"
                rows.append(row)
        _, import_filename = tempfile.mkstemp(suffix=".csv")
        self.create_csv(import_filename, rows)

        call_command("bulkimportusers", import_filename, facility=self.facility.id)

        users = FacilityUser.objects.filter(facility=self.facility)
        assert sorted(users.values_list("full_name", flat=True)) == sorted(values)
        assert sorted(users.values_list("id_number", flat=True)) == sorted(
            value.upper() for value in values
        )
        classrooms = Classroom.objects.filter(parent_id=self.facility)
        assert sorted(classrooms.values_list("name", flat=True)) == sorted(values)

    def test_dryrun_from_export_csv(self):
        with open_csv_for_reading(local_filepath=self.filename) as source:
            header = next(csv.reader(source, strict=True))
        header_translation = {
            lbl.partition("(")[2].partition(")")[0]: lbl for lbl in header
        }

        with open_csv_for_reading(local_filepath=self.filename) as source:
            reader = csv.DictReader(source, strict=True)
            per_line_errors, classes, users, roles, _ = b.csv_values_validation(
                reader, header_translation, self.facility
            )

        assert len(users) == 10  # admins have not been exported
        # assert roles[role_kinds.ADMIN] == ["facadmin"]
        assert per_line_errors == []
        assert roles[role_kinds.COACH] == ["faccoach"]
        assert "classcoach0" in roles[role_kinds.ASSIGNABLE_COACH]
        assert "classcoach1" in roles[role_kinds.ASSIGNABLE_COACH]
        enrolled_classes = classes[0]
        assert "learnerag" in enrolled_classes["classroom0"]
        assert "learnerclass0group0" in enrolled_classes["classroom0"]
        assert "learnerag" in enrolled_classes["classroom1"]
        assert "learnerclass1group0" in enrolled_classes["classroom1"]
        assigned_classes = classes[1]
        assert assigned_classes["classroom0"] == ["classcoach0"]
        assert assigned_classes["classroom1"] == ["classcoach1"]

    def test_password_is_required(self):
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "new_learner",
                None,
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
            [
                None,
                "new_coach",
                "*",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
            [
                None,
                "another_new_coach",
                "passwd1",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
        ]
        self.create_csv(new_filename, rows)

        with open_csv_for_reading(local_filepath=new_filename) as source:
            header = next(csv.reader(source, strict=True))
        header_translation = {
            lbl.partition("(")[2].partition(")")[0]: lbl for lbl in header
        }

        with open_csv_for_reading(local_filepath=new_filename) as source:
            reader = csv.DictReader(source, strict=True)
            per_line_errors, _classes, _users, _roles, _ = b.csv_values_validation(
                reader, header_translation, self.facility
            )
        assert len(per_line_errors) == 1
        assert (
            per_line_errors[0]["message"]
            == "The password field is required. To leave the password unchanged in existing users, insert an asterisk (*)"
        )
        _, out_log = tempfile.mkstemp(suffix=".txt")
        call_command(
            "bulkimportusers",
            new_filename,
            facility=self.facility.id,
            errorlines=out_log,
        )
        result = Path(out_log).read_text(encoding="utf-8").split("\n")
        # validation when checking db content should trigger an error for '*'  password for a non-existing user:
        assert "'value': '*'" in result[1]
        assert "new_coach" in result[1]
        assert "'row': 2" in result[1]

    def test_case_insensitive_usernames(self):
        _, first_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "peter",
                "password1",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
            [
                None,
                "PETER",
                "password2",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
        ]
        self.create_csv(first_filename, rows)
        call_command("bulkimportusers", first_filename, facility=self.facility.id)

        # Retrieve the user(s)
        users = FacilityUser.objects.filter(username__iexact="peter")

        # Ensure that only one user is created, and it has the latest password
        assert users.count() == 1

    def test_username_already_exists(self):
        _, first_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "peter",  # Adding the first user with the username "peter"
                "passwd1",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
        ]
        self.create_csv(first_filename, rows)

        call_command("bulkimportusers", first_filename, facility=self.facility.id)

        # Get the initial count of users with the username "peter"
        initial_peter_count = FacilityUser.all_objects.filter(username="peter").count()
        peter1 = FacilityUser.all_objects.get(username="peter")
        passwd1 = peter1.password
        # Check that the count of users with the username "peter" is one
        assert initial_peter_count == 1

        # Attempt to add another user with the same username "peter"
        _, second_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "peter",  # Attempting to add another user with the same username "peter"
                "another_password",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
        ]
        self.create_csv(second_filename, rows)

        # Check that the command raises an IntegrityError when trying to add a user with an existing username
        call_command("bulkimportusers", second_filename, facility=self.facility.id)

        # Check that the count of users with the username "peter" is still one
        assert FacilityUser.all_objects.filter(username="peter").count() == 1
        peter2 = FacilityUser.all_objects.get(username="peter")
        passwd2 = peter2.password
        # Check that the password of the existing user remains unchanged
        assert passwd2 == passwd1

    def test_username_already_exists_on_different_facility(self):
        _, first_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "peter",  # Adding the first user with the username "peter"
                "passwd1",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
        ]
        self.create_csv(first_filename, rows)

        data = create_dummy_facility_data(
            classroom_count=CLASSROOMS, learnergroup_count=1
        )

        facility2 = data["facility"]

        # First import this user into a different facility
        call_command("bulkimportusers", first_filename, facility=facility2.id)

        # Then import into the main facility and confirm that it works!
        call_command("bulkimportusers", first_filename, facility=self.facility.id)

        # Assert that we have created a user like this in both facilities.
        assert FacilityUser.all_objects.filter(
            username="peter", facility=facility2
        ).exists()
        assert FacilityUser.all_objects.filter(
            username="peter", facility=self.facility
        ).exists()

    def test_asterisk_in_password(self):
        _, first_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "new_learner",
                "passwd1",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
            [
                None,
                "new_coach",
                "passwd2",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
        ]
        self.create_csv(first_filename, rows)
        call_command("bulkimportusers", first_filename, facility=self.facility.id)
        user1 = FacilityUser.all_objects.get(username="new_learner")
        passwd1 = user1.password
        uid1 = user1.id
        user2 = FacilityUser.all_objects.get(username="new_coach")
        passwd2 = user2.password
        uid2 = user2.id

        # let's edit the users with a new import
        _, second_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                uid1,
                "new_learner",
                "passwd3",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
            [
                uid2,
                "new_coach",
                "*",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
        ]
        self.create_csv(second_filename, rows)
        call_command("bulkimportusers", second_filename, facility=self.facility.id)
        assert passwd1 != FacilityUser.all_objects.get(username="new_learner").password
        # When updating, an asterisk should keep the previous password:
        assert passwd2 == FacilityUser.all_objects.get(username="new_coach").password

    def test_delete_users_and_classes(self):
        self.import_exported_csv()

        # new csv to import and clear classes and delete non-admin users:
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "new_learner",
                "passwd1",
                None,
                "LEARNER",
                None,
                "2001",
                "FEMALE",
                "new_class",
                None,
            ],
            [
                None,
                "new_coach",
                "passwd2",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "new_class",
            ],
        ]
        self.create_csv(new_filename, rows)
        call_command(
            "bulkimportusers", new_filename, "--delete", facility=self.facility.id
        )

        # Previous users have been deleted, excepting the existing admin:
        learners = FacilityUser.all_objects.filter(
            facility=self.facility, roles__kind=None
        ).all()
        assert len(learners) == 1
        coaches = FacilityUser.all_objects.filter(
            facility=self.facility,
            roles__collection_id=self.facility,
            roles__kind=role_kinds.COACH,
        ).all()
        assert len(coaches) == 1
        admins = FacilityUser.all_objects.filter(
            facility=self.facility,
            roles__collection_id=self.facility,
            roles__kind=role_kinds.ADMIN,
        ).all()
        assert len(admins) == 0  # admins have not been exported

        new_current_classes = Classroom.objects.filter(parent_id=self.facility).all()
        for classroom in new_current_classes:
            if classroom.name != "new_class":
                # classes have been cleared:
                assert len(classroom.get_members()) == 0
                assert len(classroom.get_coaches()) == 0
            else:
                # new class has been created with one coach and learner
                assert len(classroom.get_members()) == 1
                assert len(classroom.get_coaches()) == 1

    def test_add_users_and_classes(self):
        self.import_exported_csv()
        old_users = FacilityUser.all_objects.count()
        # new csv to import and update classes, adding users and keeping previous not been in the csv:
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                None,
                "new_learner",
                "passwd1",
                None,
                "LEARNER",
                "kalite",
                "2001",
                "FEMALE",
                "classroom1,classroom0",
            ],
            [
                None,
                "new_coach",
                "passwd2",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                None,
                "classroom0",
            ],
        ]
        self.create_csv(new_filename, rows)
        call_command("bulkimportusers", new_filename, facility=self.facility.id)
        assert FacilityUser.all_objects.count() == old_users + 2
        current_classes = Classroom.objects.filter(parent_id=self.facility).all()
        for classroom in current_classes:
            if classroom.name == "classroom0":
                assert len(classroom.get_coaches()) == 2
            else:
                assert len(classroom.get_coaches()) == 1
            assert (
                len(classroom.get_members()) == 3
            )  # ['learnerag', 'learnerclassXgroup0', 'new_learner']

        # check demographics import:
        new_learner = FacilityUser.all_objects.get(username="new_learner")
        assert new_learner.gender == demographics.FEMALE
        assert new_learner.birth_year == "2001"
        assert new_learner.id_number == "KALITE"
        new_coach = FacilityUser.all_objects.get(username="new_coach")
        assert new_coach.gender == demographics.MALE

    def test_classes_names_case_insensitive(self):
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        # first inside the same csv file
        rows = [
            [
                None,
                "learner1",
                "passwd1",
                None,
                "LEARNER",
                "kalite",
                "2001",
                "FEMALE",
                " My class,another class ",
            ],
            [
                None,
                "coach1",
                "passwd2",
                None,
                "FACILITY_COACH",
                None,
                "1969",
                "MALE",
                "My Class",
                "My other class,  AnotheR ClasS",
            ],
        ]
        self.create_csv(new_filename, rows)
        call_command("bulkimportusers", new_filename, facility=self.facility.id)
        classrooms = Classroom.objects.all()
        assert len(classrooms) == 3

        # now, testing it's insensitive with database names:
        rows = [
            [
                None,
                "learner2",
                "passwd2",
                None,
                "LEARNER",
                "kolibri",
                "2001",
                "FEMALE",
                " My CLASS, Just another class ",
                "Another CLASS ",
            ]
        ]
        _, new_new_filename = tempfile.mkstemp(suffix=".csv")
        self.create_csv(new_new_filename, rows)
        call_command("bulkimportusers", new_new_filename, facility=self.facility.id)
        classrooms = Classroom.objects.all()
        assert len(classrooms) == 4

    def test_non_existing_uuid(self):
        self.import_exported_csv()
        _, new_filename = tempfile.mkstemp(suffix=".csv")
        rows = []
        with open_csv_for_reading(local_filepath=self.filename) as source:
            reader = csv.reader(source, strict=True)
            for row in reader:
                row[0] = uuid4()
                row[2] = "*"
                rows.append(row)
        self.create_csv(new_filename, rows[1:])  # remove header
        number_of_rows = len(rows) - 1  # exclude header
        # import exported csv
        _, out_log = tempfile.mkstemp(suffix=".txt")
        call_command(
            "bulkimportusers",
            new_filename,
            facility=self.facility.id,
            errorlines=out_log,
        )
        result = Path(out_log).read_text(encoding="utf-8").strip().split("\n")

        assert len(result) == number_of_rows

    def test_import_undeletes_soft_deleted_user(self):
        """Test that importing a soft-deleted user with matching UUID un-deletes them"""
        # Create a user and soft-delete them
        user = FacilityUser.objects.create(
            username="testuser",
            password=make_password("password"),
            facility=self.facility,
        )
        user.date_deleted = timezone.now()
        user.save()

        self.assertIsNotNone(FacilityUser.all_objects.get(id=user.id).date_deleted)
        self.assertFalse(FacilityUser.objects.filter(id=user.id).exists())

        _, csv_filename = tempfile.mkstemp(suffix=".csv")
        rows = [
            [
                str(user.id),
                "testuser",
                "newpassword",
                "Test User",
                "LEARNER",
                "",
                "",
                "",
                "",
                "",
            ]
        ]
        self.create_csv(csv_filename, rows)

        call_command("bulkimportusers", csv_filename, facility=self.facility.id)

        imported_user = FacilityUser.objects.get(id=user.id)
        self.assertIsNone(imported_user.date_deleted)
        self.assertEqual(imported_user.username, "testuser")
        self.assertTrue(imported_user.check_password("newpassword"))

    def test_dashed_uuid_matches_existing_user_with_delete(self):
        user = self._create_bob()

        self._import_rows(
            [self._learner_row(str(UUID(user.id)), "bob", "Robert")], "--delete"
        )

        self.assertEqual(FacilityUser.objects.get(id=user.id).full_name, "Robert")

    def test_uuid_in_any_valid_form_updates_existing_user(self):
        user = self._create_bob()
        user_uuid = UUID(user.id)
        forms = {
            "uppercase": user_uuid.hex.upper(),
            "braced": f"{{{user_uuid}}}",
            "urn": user_uuid.urn,
        }
        for form, uuid_cell in forms.items():
            with self.subTest(form=form):
                full_name = f"Bob {form}"

                self._import_rows([self._learner_row(uuid_cell, "bob", full_name)])

                self.assertEqual(
                    FacilityUser.objects.get(id=user.id).full_name, full_name
                )

    def _create_user(self, username, role_kind=None):
        user = FacilityUserFactory.create(
            username=username, full_name=username, facility=self.facility
        )
        if role_kind:
            self.facility.add_role(user, role_kind)
        return user

    def _import_user_type(self, user, user_type, *args, assigned_to=""):
        row = self._learner_row(user.id, user.username, user.full_name)
        row[4] = user_type
        row[9] = assigned_to
        return self._import_rows([row], *args)

    def _facility_role_kinds(self, user):
        return sorted(
            user.roles.filter(collection=self.facility).values_list("kind", flat=True)
        )

    def test_learner_user_type_removes_facility_role(self):
        for role_kind in (role_kinds.COACH, role_kinds.ADMIN):
            with self.subTest(role_kind=role_kind):
                user = self._create_user(f"user_{role_kind}", role_kind)

                self._import_user_type(user, "LEARNER")

                self.assertEqual(self._facility_role_kinds(user), [])

    def test_learner_user_type_removes_role_when_name_also_changes(self):
        user = self._create_user("bob", role_kinds.COACH)

        self._import_rows([self._learner_row(user.id, "bob", "Robert")])

        self.assertEqual(self._facility_role_kinds(user), [])

    def test_admin_user_type_replaces_coach_role(self):
        user = self._create_user("bob", role_kinds.COACH)

        self._import_user_type(user, "ADMIN")

        self.assertEqual(self._facility_role_kinds(user), [role_kinds.ADMIN])

    def test_username_normalized_on_save_keeps_role(self):
        user = self._create_user(
            "jos\N{LATIN SMALL LETTER E WITH ACUTE}", role_kinds.COACH
        )
        row = self._learner_row(
            user.id, "jose\N{COMBINING ACUTE ACCENT}", user.full_name
        )
        row[4] = "FACILITY_COACH"

        errors = self._import_rows([row])

        self.assertEqual(errors, [])
        self.assertEqual(self._facility_role_kinds(user), [role_kinds.COACH])

    def test_role_only_change_keeps_classes_of_user_stored_unnormalized(self):
        user = self._create_user(
            "m\N{FEMININE ORDINAL INDICATOR}jose", role_kinds.COACH
        )
        classroom = Classroom.objects.create(name="Class A", parent=self.facility)
        classroom.add_member(user)
        classroom.add_coach(user)
        row = self._learner_row(user.id, user.username, user.full_name)
        row[4] = "ADMIN"
        row[8] = row[9] = classroom.name

        errors = self._import_rows([row])

        self.assertEqual(errors, [])
        self.assertEqual(self._facility_role_kinds(user), [role_kinds.ADMIN])
        self.assertIn(user, classroom.get_members())
        self.assertIn(user, classroom.get_coaches())

    def test_class_coach_keeps_class_whatever_coaching_user_type(self):
        classroom = Classroom.objects.create(name="Class A", parent=self.facility)
        for user_type, role_kind in (
            ("FACILITY_COACH", role_kinds.COACH),
            ("CLASS_COACH", role_kinds.ASSIGNABLE_COACH),
            ("ADMIN", role_kinds.ADMIN),
        ):
            with self.subTest(user_type=user_type):
                user = self._create_user(f"user_{user_type}")
                class_role = classroom.add_coach(user)

                self._import_user_type(user, user_type, assigned_to=classroom.name)

                self.assertEqual(self._facility_role_kinds(user), [role_kind])
                self.assertIn(user, classroom.get_coaches())
                self.assertFalse(
                    DeletedModels.objects.filter(id=class_role.id).exists()
                )

    def test_coach_imported_as_learner_gets_picture_password(self):
        enable_picture_password(self.facility)
        classroom = Classroom.objects.create(name="Class A", parent=self.facility)
        for coaches_class in (False, True):
            with self.subTest(coaches_class=coaches_class):
                user = self._create_user(f"coach_{coaches_class}", role_kinds.COACH)
                if coaches_class:
                    classroom.add_coach(user)

                self._import_user_type(user, "LEARNER")

                user.refresh_from_db()
                self.assertIsNotNone(user.picture_password)

    def test_role_only_change_counts_user_as_updated(self):
        user = self._create_user("bob", role_kinds.COACH)

        self._check_reports([self._class_row(user)], users={"updated": 1})

    def test_row_shorter_than_header_creates_user(self):
        _, csv_filename = tempfile.mkstemp(suffix=".csv")
        header = list(labels.values())
        header.append(header.pop(0))
        with open_csv_for_writing(local_filepath=csv_filename) as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerow(["alice", "pw", "Alice", "LEARNER", "", "", "", "", ""])

        call_command("bulkimportusers", csv_filename, facility=self.facility.id)

        self.assertTrue(FacilityUser.objects.filter(username="alice").exists())

    def test_unknown_uuid_error_names_uuid(self):
        unknown_uuid = str(uuid4())

        [error] = self._import_rows([self._learner_row(unknown_uuid, "bob", "Bob")])

        self.assertEqual(error["field"], "UUID")
        self.assertEqual(error["value"], unknown_uuid)
        self.assertIn(unknown_uuid, error["message"])

    def _create_learners_and_renaming_rows(self):
        rows = []
        for i in range(VARIABLE_LIMIT + 1):
            user = FacilityUserFactory.create(facility=self.facility)
            rows.append(
                [user.id, user.username, "*", f"Renamed {i}", "LEARNER"] + [""] * 5
            )
        return rows

    def test_more_uuid_rows_than_variable_limit_updates_every_user(self):
        rows = self._create_learners_and_renaming_rows()

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        self._import_rows(rows)

        self.assertEqual(
            dict(
                FacilityUser.objects.filter(facility=self.facility).values_list(
                    "username", "full_name"
                )
            ),
            {row[1]: row[3] for row in rows},
        )

    def test_delete_with_more_uuid_rows_than_variable_limit_keeps_named_users(self):
        rows = self._create_learners_and_renaming_rows()
        FacilityUserFactory.create(facility=self.facility)
        admin = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_admin(admin)

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        self._import_rows(rows, "--delete")

        self.assertEqual(
            set(
                FacilityUser.all_objects.filter(facility=self.facility).values_list(
                    "username", flat=True
                )
            ),
            {row[1] for row in rows} | {admin.username},
        )

    def _create_classes_past_variable_limit(self):
        return [
            Classroom.objects.create(name=f"class{i}", parent=self.facility)
            for i in range(VARIABLE_LIMIT + 1)
        ]

    def test_delete_with_more_classes_than_variable_limit_clears_only_unnamed(self):
        named = self._create_classes_past_variable_limit()
        unnamed = Classroom.objects.create(name="unnamed", parent=self.facility)
        admin = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_admin(admin)
        named[0].add_member(admin)
        unnamed.add_member(admin)
        enrolled = ",".join(classroom.name for classroom in named)

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        self._import_rows(
            [["", "new", "pw", "New", "LEARNER", "", "", "", enrolled, ""]], "--delete"
        )

        self.assertEqual(
            list(admin.memberships.values_list("collection_id", flat=True)),
            [named[0].id],
        )

    def test_existing_user_enrolled_in_more_classes_than_variable_limit(self):
        named = self._create_classes_past_variable_limit()
        unnamed = Classroom.objects.create(name="unnamed", parent=self.facility)
        user = FacilityUserFactory.create(facility=self.facility)
        named[0].add_member(user)
        unnamed.add_member(user)
        enrolled = ",".join(classroom.name for classroom in named)

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        self._import_rows(
            [[user.id, user.username, "*", "New", "LEARNER", "", "", "", enrolled, ""]]
        )

        self.assertCountEqual(
            user.memberships.values_list("collection_id", flat=True),
            [classroom.id for classroom in named],
        )

    def test_existing_coach_assigned_to_more_classes_than_variable_limit(self):
        named = self._create_classes_past_variable_limit()
        unnamed = Classroom.objects.create(name="unnamed", parent=self.facility)
        user = FacilityUserFactory.create(facility=self.facility)
        named[0].add_coach(user)
        unnamed.add_coach(user)
        assigned = ",".join(classroom.name for classroom in named)

        lower_sqlite_variable_limit(self, VARIABLE_LIMIT)
        row = [user.id, user.username, "*", "New", "CLASS_COACH", "", "", "", ""]
        self._import_rows([[*row, assigned]])

        self.assertCountEqual(
            user.roles.filter(collection__kind="classroom").values_list(
                "collection_id", flat=True
            ),
            [classroom.id for classroom in named],
        )

    def test_failed_import_restores_language(self):
        manager = b.BulkUserImportManager(
            "nonexistent.csv", facility_id=self.facility.id, locale="fr-fr"
        )
        with translation.override("en"):
            with self.assertRaises(BulkUserImportError):
                manager.run()
            self.assertEqual(translation.get_language(), "en")

    def _learner_row(self, uuid_cell, username, full_name, password="*"):
        return [uuid_cell, username, password, full_name, "LEARNER", "", "", "", "", ""]

    def _import_rows(self, rows, *args):
        _, errorlines = tempfile.mkstemp(suffix=".txt")
        _, csv_filename = tempfile.mkstemp(suffix=".csv")
        self.create_csv(csv_filename, rows)
        call_command(
            "bulkimportusers",
            csv_filename,
            *args,
            facility=self.facility.id,
            errorlines=errorlines,
        )
        return [
            ast.literal_eval(line)
            for line in Path(errorlines).read_text(encoding="utf-8").splitlines()
        ]

    def _class_row(self, user, enrolled_in="", assigned_to="", user_type="LEARNER"):
        row = self._learner_row(user.id, user.username, user.full_name)
        row[4] = user_type
        row[8:] = [enrolled_in, assigned_to]
        return row

    def _check_reports(self, rows, *args, users=None, classes=None):
        expected = {
            "Users report: %s": {
                "created": 0,
                "updated": 0,
                "deleted": 0,
                **(users or {}),
            },
            "Classes report: %s": {
                "created": 0,
                "updated": 0,
                "cleared": 0,
                **(classes or {}),
            },
        }
        for dryrun in (["--dryrun"], []):
            with self.subTest(dryrun=dryrun):
                with self.assertLogs(
                    "kolibri.core.auth.utils.bulk_import", level="INFO"
                ) as logs:
                    self._import_rows(rows, *args, *dryrun)
                reports = {
                    record.msg: record.args
                    for record in logs.records
                    if record.msg in expected
                }
                self.assertEqual(reports, expected)

    def _create_ann_in_a_and_bob_in_b(self):
        ann, bob = self._create_user("ann"), self._create_user("bob")
        classrooms = [
            Classroom.objects.create(name=name, parent=self.facility)
            for name in ("A", "B", "Empty")
        ]
        classrooms[0].add_member(ann)
        classrooms[1].add_member(bob)
        return (ann, bob, *classrooms)

    def _create_bob(self, **kwargs):
        return FacilityUser.objects.create(
            username="bob",
            full_name="Bob",
            password=make_password("password"),
            facility=self.facility,
            **kwargs,
        )

    def test_rename_to_unused_username_saves_it(self):
        user = self._create_bob()

        errors = self._import_rows(
            [self._learner_row(user.id, "robert", user.full_name)]
        )

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertEqual(user.username, "robert")
        self.assertEqual(
            authenticate(
                username="robert", password="password", facility=self.facility
            ),
            user,
        )

    def test_case_only_rename_saves_it(self):
        user = self._create_bob()

        errors = self._import_rows([self._learner_row(user.id, "Bob", user.full_name)])

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertEqual(user.username, "Bob")

    def test_rename_to_another_users_username_is_rejected(self):
        user = self._create_bob()
        FacilityUser.objects.create(username="ROBERT", facility=self.facility)
        FacilityUser.objects.create(
            username="robert", facility=self.facility, date_deleted=timezone.now()
        )

        errors = self._import_rows(
            [self._learner_row(user.id, "robert", user.full_name)]
        )

        self.assertEqual(
            [(e["field"], e["message"]) for e in errors],
            [("USERNAME", "Username is duplicated")],
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "bob")

    def test_case_only_rename_to_live_users_username_is_rejected(self):
        user = self._create_bob()
        FacilityUser.objects.create(username="BOB", facility=self.facility)

        errors = self._import_rows([self._learner_row(user.id, "BOB", user.full_name)])

        self.assertEqual(
            [(e["field"], e["message"]) for e in errors],
            [("USERNAME", "Username is duplicated")],
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "bob")

    def test_normalized_rename_to_another_users_username_is_rejected(self):
        user = self._create_bob()
        FacilityUser.objects.create(username="robert", facility=self.facility)
        requested_username = "\N{FULLWIDTH LATIN SMALL LETTER R}obert"

        errors = self._import_rows(
            [self._learner_row(user.id, requested_username, "Bob")]
        )

        self.assertEqual(
            [(e["message"], e["value"]) for e in errors],
            [("Username is duplicated", requested_username)],
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "bob")

    def test_rename_to_soft_deleted_users_username_saves_it(self):
        user = self._create_bob()
        FacilityUser.objects.create(
            username="Robert", facility=self.facility, date_deleted=timezone.now()
        )

        errors = self._import_rows(
            [self._learner_row(user.id, "robert", user.full_name)]
        )

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertEqual(user.username, "robert")

    def test_new_user_with_soft_deleted_users_username_is_created(self):
        deleted = FacilityUser.objects.create(
            username="Robert", facility=self.facility, date_deleted=timezone.now()
        )

        errors = self._import_rows(
            [["", "robert", "password", "Robert", "LEARNER", "", "", "", "", ""]]
        )

        self.assertEqual(errors, [])
        self.assertNotEqual(
            FacilityUser.objects.get(username="robert", facility=self.facility).id,
            deleted.id,
        )

    def test_restoring_user_whose_username_is_now_taken_is_rejected(self):
        user = self._create_bob(date_deleted=timezone.now())
        live_user = FacilityUser.objects.create(username="Bob", facility=self.facility)

        errors = self._import_rows([self._learner_row(user.id, "bob", "Bobby")])

        self.assertEqual(
            [(e["field"], e["message"]) for e in errors],
            [("USERNAME", "Username is duplicated")],
        )
        self.assertEqual(
            FacilityUser.objects.get(username__iexact="bob", facility=self.facility),
            live_user,
        )
        self.assertIsNotNone(FacilityUser.all_objects.get(id=user.id).date_deleted)

    def test_restoring_user_past_soft_deleted_namesake_saves_it(self):
        user = self._create_bob(date_deleted=timezone.now())
        self._create_bob(date_deleted=timezone.now())

        errors = self._import_rows([self._learner_row(user.id, "bob", "Bobby")])

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertIsNone(user.date_deleted)

    def test_rename_preserves_current_enrollment(self):
        user = self._create_bob()
        classroom = Classroom.objects.create(name="Bobs class", parent=self.facility)
        classroom.add_member(user)
        row = self._learner_row(user.id, "robert", user.full_name)
        row[8] = classroom.name

        errors = self._import_rows([row])

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertEqual(user.username, "robert")
        self.assertIn(user, classroom.get_members())

    def test_rename_preserves_class_coach_assignment(self):
        user = self._create_bob()
        classroom = Classroom.objects.create(name="Bobs class", parent=self.facility)
        classroom.add_coach(user)
        row = self._learner_row(user.id, "robert", user.full_name)
        row[4] = "CLASS_COACH"
        row[9] = classroom.name

        errors = self._import_rows([row])

        self.assertEqual(errors, [])
        user.refresh_from_db()
        self.assertEqual(user.username, "robert")
        self.assertIn(user, classroom.get_coaches())

    def test_rejected_rename_with_delete_keeps_others_in_named_class(self):
        user = self._create_bob()
        FacilityUser.objects.create(username="dave", facility=self.facility)
        admin = FacilityUser.objects.create(username="ann", facility=self.facility)
        self.facility.add_admin(admin)
        classroom = Classroom.objects.create(name="East", parent=self.facility)
        classroom.add_member(user)
        classroom.add_member(admin)
        row = self._learner_row(user.id, "dave", user.full_name)
        row[8] = classroom.name

        errors = self._import_rows([row], "--delete")

        self.assertEqual([e["message"] for e in errors], ["Username is duplicated"])
        self.assertCountEqual(classroom.get_members(), [user, admin])

    def test_rejected_rename_keeps_classes(self):
        user = self._create_bob()
        FacilityUser.objects.create(username="robert", facility=self.facility)
        enrolled_class = Classroom.objects.create(
            name="Bobs class", parent=self.facility
        )
        enrolled_class.add_member(user)
        coached_class = Classroom.objects.create(
            name="Bobs coached class", parent=self.facility
        )
        coached_class.add_coach(user)
        row = self._learner_row(user.id, "robert", user.full_name)
        row[4] = "CLASS_COACH"
        row[8:] = [f"{enrolled_class.name},South", f"{coached_class.name},East"]

        for args in ((), ("--delete",)):
            with self.subTest(args=args):
                errors = self._import_rows([row], *args)

                self.assertEqual(
                    [e["message"] for e in errors], ["Username is duplicated"]
                )
                self.assertIn(user, enrolled_class.get_members())
                self.assertIn(user, coached_class.get_coaches())
                self.assertFalse(
                    Classroom.objects.filter(
                        parent=self.facility, name__in=("South", "East")
                    ).exists()
                )

    def test_repeated_uuid_is_a_row_error(self):
        user = self._create_bob()
        ann = FacilityUser.objects.create(
            username="ann", facility=self.facility, password=user.password
        )
        north = Classroom.objects.create(name="North", parent=self.facility)
        north.add_member(ann)
        south = Classroom.objects.create(name="South", parent=self.facility)
        south.add_member(user)
        dashed_uuid = str(UUID(user.id))
        errors = self._import_rows(
            [
                [user.id, "robert", "*", "Robert", "LEARNER", "", "", "", "North", ""],
                [dashed_uuid, "bob2", "*", "Bob", "LEARNER", "", "", "", "New", ""],
                [ann.id, "ann", "*", "Ann", "LEARNER", "", "", "", "South", ""],
                ["", "carol", "passwd", "Carol", "LEARNER", "", "", "", "", ""],
            ]
        )

        self.assertEqual(
            [(e["row"], e["field"], e["message"], e["value"]) for e in errors],
            [(2, "UUID", "Database ID is duplicated", dashed_uuid)],
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "robert")
        self.assertEqual(user.full_name, "Robert")
        self.assertTrue(FacilityUser.objects.filter(username="carol").exists())
        self.assertCountEqual(north.get_members(), [user])
        self.assertCountEqual(south.get_members(), [ann])
        self.assertFalse(
            Classroom.objects.filter(parent=self.facility, name="New").exists()
        )

    def test_repeated_uuid_after_invalid_row_keeps_user_and_enrollment_with_delete(
        self,
    ):
        user = self._create_bob()
        absent_user = FacilityUser.objects.create(
            username="carol", facility=self.facility
        )
        classroom = Classroom.objects.create(name="North", parent=self.facility)
        classroom.add_member(user)
        repeat = self._learner_row(str(UUID(user.id)), "bobby", "Robert")
        repeat[8] = classroom.name

        errors = self._import_rows(
            [self._learner_row(user.id, user.username, "B" * 126), repeat],
            "--delete",
        )

        self.assertEqual(
            [(e["row"], e["field"]) for e in errors], [(1, "FULL_NAME"), (2, "UUID")]
        )
        self.assertEqual(errors[1]["message"], "Database ID is duplicated")
        user.refresh_from_db()
        self.assertEqual(user.username, "bob")
        self.assertEqual(user.full_name, "Bob")
        self.assertCountEqual(classroom.get_members(), [user])
        self.assertFalse(FacilityUser.all_objects.filter(id=absent_user.id).exists())

    def test_invalid_csv_uuid_does_not_stop_import(self):
        errors = self._import_rows(
            [
                self._learner_row("not-a-uuid", "bob", "Bob"),
                self._learner_row("", "carol", "Carol", password="password"),
            ]
        )

        self.assertEqual(
            [(e["row"], e["field"], e["message"]) for e in errors],
            [(1, "UUID", "Database ID is not valid")],
        )
        self.assertTrue(FacilityUser.objects.filter(username="carol").exists())

    def test_delete_keeps_user_matched_by_rejected_uuidless_row(self):
        bob = self._create_bob()
        omitted = FacilityUser.objects.create(username="carol", facility=self.facility)
        rejected = self._learner_row("", "bob", bob.full_name, password="password")

        errors = self._import_rows([rejected], "--delete")

        self.assertEqual(
            [(e["row"], e["message"]) for e in errors],
            [(1, "Username is duplicated")],
        )
        self.assertTrue(FacilityUser.objects.filter(pk=bob.pk).exists())
        self.assertFalse(FacilityUser.all_objects.filter(pk=omitted.pk).exists())

    def test_delete_keeps_user_matched_by_short_uuidless_row(self):
        bob = self._create_bob()
        omitted = FacilityUser.objects.create(username="dan", facility=self.facility)

        errors = self._import_rows(
            [
                ["", "bob", "password", "Bob"],
                self._learner_row("", "carol", "Carol", password="password"),
            ],
            "--delete",
        )

        self.assertEqual([e["row"] for e in errors], [1])
        self.assertTrue(FacilityUser.objects.filter(pk=bob.pk).exists())
        self.assertTrue(FacilityUser.objects.filter(username="carol").exists())
        self.assertFalse(FacilityUser.all_objects.filter(pk=omitted.pk).exists())

    def test_delete_keeps_user_matched_by_uuidless_row_missing_uuid_cell(self):
        bob = self._create_bob()
        _, csv_filename = tempfile.mkstemp(suffix=".csv")
        header = list(labels.values())
        header.append(header.pop(0))
        with open_csv_for_writing(local_filepath=csv_filename) as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerow(["bob", "pw", "Bob", "LEARNER", "", "", "", "", ""])
            writer.writerow(["carol", "pw", "C", "LEARNER", "", "", "", "", ""])

        call_command(
            "bulkimportusers", csv_filename, "--delete", facility=self.facility.id
        )

        self.assertTrue(FacilityUser.objects.filter(pk=bob.pk).exists())
        self.assertTrue(FacilityUser.objects.filter(username="carol").exists())

    def test_model_invalid_rename_does_not_save_or_change_enrollment(self):
        user = self._create_bob()
        north = Classroom.objects.create(name="North", parent=self.facility)
        south = Classroom.objects.create(name="South", parent=self.facility)
        north.add_member(user)
        invalid_username = "r" * 31
        rename = self._learner_row(user.id, invalid_username, "Bob")
        rename[8] = south.name
        carol = ["", "carol", "password", "Carol", "LEARNER", "", "", "", "South", ""]

        errors = self._import_rows([rename, carol], "--delete")

        self.assertEqual(
            [(e["row"], e["field"], e["value"]) for e in errors],
            [(1, "username", invalid_username)],
        )
        user.refresh_from_db()
        self.assertEqual(user.username, "bob")
        self.assertIn(user, north.get_members())
        self.assertNotIn(user, south.get_members())
        self.assertIn(
            FacilityUser.objects.get(username="carol", facility=self.facility),
            south.get_members(),
        )

    def test_model_invalid_rename_does_not_create_classes(self):
        user = self._create_bob()
        row = self._learner_row(user.id, "r" * 31, "Bob")
        row[4] = "CLASS_COACH"
        row[8:] = ["South", "East"]

        errors = self._import_rows([row])

        self.assertEqual([e["field"] for e in errors], ["username"])
        self.assertFalse(
            Classroom.objects.filter(
                parent=self.facility, name__in=("South", "East")
            ).exists()
        )

    def test_restored_unchanged_soft_deleted_user_is_undeleted(self):
        ann, bob, a, _, _ = self._create_ann_in_a_and_bob_in_b()
        ann.date_deleted = timezone.now()
        ann.save()

        self._check_reports(
            [self._class_row(ann, "A"), self._class_row(bob, "B")],
            users={"updated": 1},
            classes={"updated": 1},
        )

        self.assertCountEqual(a.get_members(), [ann])

    def test_unchanged_user_gets_new_enrollment(self):
        ann, _, a, b, _ = self._create_ann_in_a_and_bob_in_b()

        self._check_reports(
            [self._class_row(ann, "A,B")],
            users={"updated": 1},
            classes={"updated": 1},
        )

        self.assertIn(ann, a.get_members())
        self.assertIn(ann, b.get_members())

    def test_unchanged_user_gets_new_assignment(self):
        coach = self._create_user("coach", role_kinds.COACH)
        classroom = Classroom.objects.create(name="A", parent=self.facility)

        self._check_reports(
            [self._class_row(coach, "", "A", "FACILITY_COACH")],
            users={"updated": 1},
            classes={"updated": 1},
        )

        self.assertCountEqual(classroom.get_coaches(), [coach])

    def test_cleared_enrollment_counts_user_and_unnamed_class(self):
        ann, bob, a, _, _ = self._create_ann_in_a_and_bob_in_b()

        self._check_reports(
            [self._class_row(ann), self._class_row(bob, "B")],
            users={"updated": 1},
            classes={"updated": 1},
        )

        self.assertCountEqual(a.get_members(), [])

    def test_removed_assignment_counts_only_class_that_loses_coach(self):
        coach = self._create_user("coach", role_kinds.COACH)
        a, b = (
            Classroom.objects.create(name=name, parent=self.facility) for name in "AB"
        )
        a.add_coach(coach)
        b.add_coach(coach)

        self._check_reports(
            [self._class_row(coach, "", "A", "FACILITY_COACH")],
            users={"updated": 1},
            classes={"updated": 1},
        )

        self.assertCountEqual(a.get_coaches(), [coach])
        self.assertCountEqual(b.get_coaches(), [])

    def test_class_named_only_by_rejected_row_is_not_counted(self):
        ann, *_ = self._create_ann_in_a_and_bob_in_b()
        rejected = self._class_row(ann, "A")
        rejected[1] = "bob"

        self._check_reports([rejected])

    def test_file_that_changes_nothing_reports_no_change(self):
        ann, bob, *_ = self._create_ann_in_a_and_bob_in_b()
        rows = [self._class_row(ann, "A"), self._class_row(bob, "B")]

        for args in ((), ("--delete",)):
            with self.subTest(args=args):
                self._check_reports(rows, *args)

    def test_delete_counts_changed_classes_as_cleared_or_updated(self):
        ann, bob, _, b, _ = self._create_ann_in_a_and_bob_in_b()
        b.add_member(self._create_user("omitted"))

        self._check_reports(
            [self._class_row(ann, "New"), self._class_row(bob, "B")],
            "--delete",
            users={"updated": 1, "deleted": 1},
            classes={"created": 1, "updated": 1, "cleared": 1},
        )

    def test_delete_counts_class_losing_only_its_coach_as_cleared(self):
        coach = self._create_user("coach", role_kinds.COACH)
        bob = self._create_user("bob")
        Classroom.objects.create(name="A", parent=self.facility).add_coach(coach)

        self._check_reports(
            [self._class_row(bob)],
            "--delete",
            users={"deleted": 1},
            classes={"cleared": 1},
        )

    def test_delete_does_not_count_class_of_soft_deleted_user_as_cleared(self):
        ann, bob, *_ = self._create_ann_in_a_and_bob_in_b()
        ann.date_deleted = timezone.now()
        ann.save()

        self._check_reports(
            [self._class_row(bob, "B")], "--delete", users={"deleted": 1}
        )

    def test_new_user_with_class_is_not_counted_as_updated(self):
        Classroom.objects.create(name="A", parent=self.facility)
        row = self._learner_row("", "new", "New", password="pw")
        row[8] = "A"

        self._check_reports([row], users={"created": 1}, classes={"updated": 1})
