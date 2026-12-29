import csv
import logging
import ntpath
import os
import re
from collections import defaultdict
from uuid import UUID

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.exceptions import ValidationError
from django.utils import translation
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop
from django.utils.translation import pgettext_lazy

from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.constants.collection_kinds import CLASSROOM
from kolibri.core.auth.constants.demographics import choices
from kolibri.core.auth.constants.demographics import DEFERRED
from kolibri.core.auth.errors import BulkUserImportError
from kolibri.core.auth.models import Classroom
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import Membership
from kolibri.core.auth.models import Role
from kolibri.core.tasks.utils import JobProgressMixin
from kolibri.core.utils.csv import open_csv_for_reading

logger = logging.getLogger(__name__)

# TODO: decide whether these should be internationalized
fieldnames = (
    "UUID",
    "USERNAME",
    "PASSWORD",
    "FULL_NAME",
    "USER_TYPE",
    "IDENTIFIER",
    "BIRTH_YEAR",
    "GENDER",
    "ENROLLED_IN",
    "ASSIGNED_TO",
)


# These constants must be entered vertbatim in the CSV
roles_map = {
    "LEARNER": None,
    "ADMIN": role_kinds.ADMIN,
    "FACILITY_COACH": role_kinds.COACH,
    "CLASS_COACH": role_kinds.ASSIGNABLE_COACH,
}

# Error messages ###
UNEXPECTED_EXCEPTION = 0
TOO_LONG = 1
INVALID = 2
DUPLICATED_USERNAME = 3
INVALID_USERNAME = 4
REQUIRED_COLUMN = 5
INVALID_HEADER = 6
NO_FACILITY = 7
FILE_READ_ERROR = 8
FILE_WRITE_ERROR = 9
REQUIRED_PASSWORD = 10
NON_EXISTENT_UUID = 11
INVALID_UUID = 12
MISSING_ROW_COLUMNS = 13
DUPLICATED_UUID = 14
FACILITY_NOT_FOUND = _("Facility with ID {facility_id!r} does not exist")
EMPTY_FILE_MESSAGE = gettext_noop(
    "The selected file is empty. Select a CSV file that contains users."
)

MESSAGES = {
    UNEXPECTED_EXCEPTION: pgettext_lazy(
        "Error message that might appear when there's a programming error importing a CSV file",
        "Unexpected error [{}]: {}",
    ),
    TOO_LONG: pgettext_lazy(
        "Error when the command is executed in the Terminal (command prompt)",
        "Value in column '{}' has too many characters",
    ),
    INVALID: _("Value in column '{}' not valid"),
    DUPLICATED_USERNAME: _("Username is duplicated"),
    INVALID_USERNAME: _(
        "Username only can contain characters, numbers and underscores"
    ),
    REQUIRED_COLUMN: pgettext_lazy(
        "Error message indicating that the CSV file selected for import is missing a required column",
        "The column '{}' is required",
    ),
    MISSING_ROW_COLUMNS: _("This row is missing cells for these columns: {columns}"),
    INVALID_HEADER: pgettext_lazy(
        "Error message indicating that one column header in the CSV file selected for import is missing or incorrect",
        "Incorrect header label found in the first row",
    ),
    NO_FACILITY: pgettext_lazy(
        "Error when the command is executed in the Terminal (command prompt)",
        "No default facility exists. Make sure to set up a facility on the  device before importing users and classes",
    ),
    FILE_READ_ERROR: _("Error trying to read csv file: {}"),
    FILE_WRITE_ERROR: _("Error trying to write csv file"),
    REQUIRED_PASSWORD: _(
        "The password field is required. To leave the password unchanged in existing users, insert an asterisk (*)"
    ),
    NON_EXISTENT_UUID: _(
        "Cannot update user with ID: '{}' because no user with that database ID exists in this facility"
    ),
    INVALID_UUID: _("Database ID is not valid"),
    DUPLICATED_UUID: _("Database ID is duplicated"),
}

# Validators ###


def number_range(min, max, allow_null=False):
    """
    Return a value check function which raises a ValueError if the supplied
    value is less than `min` or greater than `max`.
    """

    def checker(v):
        if v == DEFERRED:
            return checker
        if allow_null and not v:
            return None

        if v is None or (int(v) < min or int(v) > max):
            raise ValueError(v)
        return None

    return checker


def not_empty():
    """
    Return a value check function which raises a ValueError if the supplied
    value is None or an empty string
    """

    def checker(v):
        if v is None:
            raise ValueError(v)
        if len(v) == 0:
            raise ValueError(v)

    return checker


def value_length(length, allow_null=False, multiple=False):
    """
    Return a value check function which raises a ValueError if the supplied
    value has a length greater than 'length'
    If null is not True raises a ValueError if the supplied value is None.
    If multiple is True it checks the length of each of the separated by commas value
    """

    def checker(v):
        def check_single_value(v):
            if v is None or len(v) > length:
                raise ValueError(v)

        if v == DEFERRED:
            return checker
        if allow_null and v is None:
            return None
        if multiple:
            values = v.split(",")
            for value in values:
                check_single_value(value)
        else:
            check_single_value(v)
        return None

    return checker


def valid_uuid(allow_null=True):
    """
    Return a value check function which raises a ValueError if the supplied
    value is ot a valid uuid
    """

    def checker(v):
        if allow_null and (v is None or v == ""):
            return
        try:
            UUID(v)
        except (ValueError, TypeError) as e:
            raise ValueError(v) from e

    return checker


def enumeration(*args):
    """
    Return a value check function which raises a ValueError if the value (case
    insensitive) is not in the enumeration of values provided by args.
    """
    if len(args) == 1:
        # assume the first argument defines the membership
        members = args[0].lower()
    else:
        members = tuple(map(str.lower, args))

    def checker(value):
        if value == DEFERRED:
            return checker
        if value.lower() not in members:
            raise ValueError(value)
        return None

    return checker


def valid_name(username=True, allow_null=False):
    """
    Return a value check function which raises a ValueError if the value has
    some of the punctuaction chars that are not allowed.
    If username is False it allows spaces, slashes and hyphens.
    If null is not True raises a ValueError if the supplied value is None.
    """

    def checker(v):
        if allow_null and v is None:
            return checker
        if v is None:
            raise ValueError(v)
        has_punc = r"[\s`~!@#$%^&*()\-+={}\[\]\|\\\/:;\"'<>,\.\?]"
        if not username:
            has_punc = r"[`~!@#$%^&*()\+={}\[\]\|\\\/:;\"'<>\.\?]"
        if re.search(has_punc, v):
            raise ValueError(v)
        return None

    return checker


def reverse_dict(original):
    """
    Returns a dictionary based on an original dictionary
    where previous keys are values and previous values pass
    to be the keys
    """
    final = {}
    for k, value in original.items():
        if isinstance(value, list):
            for v in value:
                final.setdefault(v, []).append(k)
        else:
            final.setdefault(value, []).append(k)
    return final


class Validator:
    """
    Class to apply different validation checks on a CSV data reader.
    """

    def __init__(self, header_translation, facility):
        self._checks = []
        self.classrooms = {}
        self.coach_classrooms = {}
        self.users = {}
        self.uuids = set()
        self.listed_user_ids = set()
        self.header_translation = header_translation
        self.roles = {r: [] for r in roles_map.values() if r is not None}
        self.facility = facility

    def add_check(self, header_name, check, message):
        """
        Add a header check, i.e., check whether the header record is consistent
        with the expected field names.
        `header_name` - name of the header for the column to be checked
        `check`- function to be used as validator of the values in the column
        `message` - problem message to report if a value is not valid
        """
        self._checks.append((header_name, check, message))

    def names_existing_user(self, row):
        username = row.get(self.header_translation["USERNAME"])
        if row.get(self.header_translation["UUID"]) or username is None:
            return False
        # Check if a user with the provided username exists (case-insensitive),
        # preferring the username as written to the one that would be saved
        for name in (username, FacilityUser.normalize_username(username)):
            existing_user_id = (
                FacilityUser.objects.filter(
                    username__iexact=name, facility=self.facility
                )
                .values_list("id", flat=True)
                .first()
            )
            if existing_user_id:
                break
        if existing_user_id is None:
            return False
        self.listed_user_ids.add(existing_user_id)
        return True

    def _stored_username(self, row):
        try:
            uuid = UUID(row.get(self.header_translation["UUID"])).hex
        except (ValueError, TypeError):
            return None
        return (
            FacilityUser.all_objects.filter(id=uuid, facility=self.facility)
            .values_list("username", flat=True)
            .first()
        )

    def get_username(self, row):
        username = row.get(self.header_translation["USERNAME"])
        normalized = FacilityUser.normalize_username(username)
        # a row repeating a stored username may not rename the user, so keep it
        if username != normalized and username != self._stored_username(row):
            username = normalized
        lowercase_username = username.lower()

        # Convert existing keys in self.users to lowercase
        lowercase_users = {key.lower(): value for key, value in self.users.items()}
        if lowercase_username in lowercase_users:
            return None  # Duplicate username

        return username

    def claim_uuid(self, row):
        try:
            uuid = UUID(row.get(self.header_translation["UUID"])).hex
        except (ValueError, TypeError):
            return True
        if uuid in self.uuids:
            return False
        self.uuids.add(uuid)
        self.listed_user_ids.add(uuid)
        return True

    def check_classroom(self, row, username):
        def append_users(class_list, key):
            class_list_normalized = {c.lower(): c for c in class_list}
            try:
                classes_list = [c.strip() for c in row.get(key, None).split(",")]
                for classroom in classes_list:
                    if not classroom:
                        continue
                    if classroom.lower() in class_list_normalized:
                        classroom_real_name = class_list_normalized[classroom.lower()]
                        class_list[classroom_real_name].append(username)
                    else:
                        class_list[classroom] = [username]
                        class_list_normalized[classroom.lower()] = classroom
            except AttributeError:
                # there are not members of 'key'
                pass

        # enrolled learners:
        append_users(self.classrooms, self.header_translation["ENROLLED_IN"])

        # assigned coaches
        user_role = row.get(self.header_translation["USER_TYPE"], "LEARNER").upper()
        if user_role != "LEARNER":
            # a student can't be assigned to coach a classroom
            append_users(self.coach_classrooms, self.header_translation["ASSIGNED_TO"])
            self.roles[roles_map[user_role]].append(username)

    def _field_errors(self, row, position):
        for header_name, check, message in self._checks:
            value = row[self.header_translation[header_name]]
            checked = value
            # existing users are checked by full_clean, if the row changes them
            if header_name == "USERNAME" and not row.get(
                self.header_translation["UUID"]
            ):
                checked = FacilityUser.normalize_username(value)
            try:
                check(checked)
            except ValueError:
                pass
            except Exception as error:
                message = MESSAGES[UNEXPECTED_EXCEPTION].format(
                    error.__class__.__name__, error
                )
            else:
                continue
            yield {
                "row": position,
                "message": message,
                "field": header_name,
                "value": None if header_name == "PASSWORD" else value,
            }

    def validate(self, data):
        """
        Validate `data` and return an iterator over errors found.
        """
        optional_columns = {
            self.header_translation[name]
            for name in ("UUID", "ENROLLED_IN", "ASSIGNED_TO")
        }
        for position, row in enumerate(data, start=1):
            uuid_claimed = self.claim_uuid(row)
            username_taken = self.names_existing_user(row)
            missing = [
                name
                for name, value in row.items()
                if value is None and name not in optional_columns
            ]
            if missing:
                columns = ", ".join(missing)
                yield {
                    "row": position,
                    "message": (
                        MESSAGES[REQUIRED_COLUMN].format(columns)
                        if len(missing) == 1
                        else MESSAGES[MISSING_ROW_COLUMNS].format(columns=columns)
                    ),
                    "field": columns,
                    "value": None,
                }
                continue
            username = None if username_taken else self.get_username(row)
            if not username:
                yield {
                    "row": position,
                    "message": MESSAGES[DUPLICATED_USERNAME],
                    "field": "USERNAME",
                    "value": row.get(self.header_translation["USERNAME"]),
                }
            if not uuid_claimed:
                yield {
                    "row": position,
                    "message": MESSAGES[DUPLICATED_UUID],
                    "field": "UUID",
                    "value": row.get(self.header_translation["UUID"]),
                }
            field_errors = list(self._field_errors(row, position))
            yield from field_errors
            if not username or not uuid_claimed or field_errors:
                continue
            # if there aren't any errors, let's add the user and classes
            self.check_classroom(row, username)
            row["position"] = position
            self.users[username] = row


def csv_values_validation(reader, header_translation, facility):
    validator = Validator(header_translation, facility)
    validator.add_check("UUID", valid_uuid(), MESSAGES[INVALID_UUID])
    validator.add_check(
        "FULL_NAME", value_length(125), MESSAGES[TOO_LONG].format("FULL_NAME")
    )
    validator.add_check(
        "BIRTH_YEAR",
        number_range(1900, 99999, allow_null=True),
        MESSAGES[INVALID].format("BIRTH_YEAR"),
    )
    validator.add_check(
        "USERNAME", value_length(125), MESSAGES[TOO_LONG].format("USERNAME")
    )
    validator.add_check("USERNAME", valid_name(), MESSAGES[INVALID_USERNAME])
    validator.add_check(
        "USERNAME", not_empty(), MESSAGES[REQUIRED_COLUMN].format("USERNAME")
    )
    validator.add_check(
        "PASSWORD", value_length(128), MESSAGES[TOO_LONG].format("PASSWORD")
    )
    validator.add_check("PASSWORD", not_empty(), MESSAGES[REQUIRED_PASSWORD])
    validator.add_check(
        "USER_TYPE",
        enumeration(*roles_map.keys()),
        MESSAGES[INVALID].format("USER_TYPE"),
    )

    validator.add_check(
        "GENDER",
        enumeration("", *tuple(str(val[0]) for val in choices)),
        MESSAGES[INVALID].format("GENDER"),
    )
    validator.add_check(
        "IDENTIFIER", value_length(64), MESSAGES[TOO_LONG].format("IDENTIFIER")
    )
    validator.add_check(
        "ENROLLED_IN",
        value_length(50, allow_null=True, multiple=True),
        MESSAGES[TOO_LONG].format("Class name"),
    )
    validator.add_check(
        "ASSIGNED_TO",
        value_length(50, allow_null=True, multiple=True),
        MESSAGES[TOO_LONG].format("Class name"),
    )

    per_line_errors = list(validator.validate(reader))
    # cleaning classes names:
    normalized_learner_classroooms = {c.lower(): c for c in validator.classrooms}
    coach_classrooms = list(validator.coach_classrooms)
    for classroom in coach_classrooms:
        normalized_name = classroom.lower()
        if normalized_name in normalized_learner_classroooms:
            real_name = normalized_learner_classroooms[normalized_name]
            if classroom != real_name:
                validator.coach_classrooms[real_name] = validator.coach_classrooms.pop(
                    classroom
                )
    return (
        per_line_errors,
        (validator.classrooms, validator.coach_classrooms),
        validator.users,
        validator.roles,
        validator.listed_user_ids,
    )


def get_bulk_user_facility(facility_id, error_class):
    if facility_id is None:
        facility = Facility.get_default_facility()
        if not facility:
            raise error_class(str(MESSAGES[NO_FACILITY]))
        return facility

    try:
        return Facility.objects.get(pk=facility_id)
    except (Facility.DoesNotExist, ValueError) as error:
        raise error_class(FACILITY_NOT_FOUND.format(facility_id=facility_id)) from error


class BulkUserImportManager(JobProgressMixin):
    def __init__(
        self,
        filepath,
        facility_id=None,
        userid=None,
        locale=None,
        dryrun=False,
        delete=False,
        use_storage=False,
        errorlines=None,
    ):
        self.filepath = filepath
        self.facility_id = facility_id
        self.userid = userid
        self.locale = locale or settings.LANGUAGE_CODE
        self.dryrun = dryrun
        self.delete = delete
        self.use_storage = use_storage
        self.errorlines = errorlines
        super().__init__()

    def append_error(self, msg):
        # force translation to str type, to be serialized into json:
        translation.activate(self.locale)
        self.overall_error.append(str(msg))

    def validate_csv_header(self, header):
        if header is None:
            self.append_error(
                translation.gettext(EMPTY_FILE_MESSAGE)
                if self.job
                else EMPTY_FILE_MESSAGE
            )
            return
        self.header_translation = {
            label
            if "(" not in label
            else label.partition("(")[2].partition(")")[0]: label
            for label in header
        }
        if self.header_translation.keys() - fieldnames:
            self.append_error(MESSAGES[INVALID_HEADER])
            return
        for column in fieldnames:
            if column not in self.header_translation:
                self.append_error(MESSAGES[REQUIRED_COLUMN].format(column))

    def get_field_values(self, user_row):
        password = user_row.get(self.header_translation["PASSWORD"], None)
        if password != "*":
            password = make_password(password)
        else:
            password = None

        gender = user_row.get(self.header_translation["GENDER"], "").strip().upper()
        gender = "" if gender == DEFERRED else gender
        birth_year = (
            user_row.get(self.header_translation["BIRTH_YEAR"], "").strip().upper()
        )
        birth_year = "" if birth_year == DEFERRED else birth_year
        id_number = (
            user_row.get(self.header_translation["IDENTIFIER"], "").strip().upper()
        )
        id_number = "" if id_number == DEFERRED else id_number
        full_name = user_row.get(self.header_translation["FULL_NAME"], None)
        uuid = user_row.get(self.header_translation["UUID"], "")

        return {
            "uuid": UUID(uuid).hex if uuid else "",
            "username": user_row.get(self.header_translation["USERNAME"], ""),
            "password": password,
            "gender": gender,
            "birth_year": birth_year,
            "id_number": id_number,
            "full_name": full_name,
        }

    def compare_fields(self, user_obj, values):
        changed = False
        for field in values:
            if field == "uuid":
                continue  # uuid can't be updated
            if field == "password" and values["password"] is None:
                continue  # keep the existing password
            if getattr(user_obj, field) != values[field]:
                changed = True
                setattr(user_obj, field, values[field])
        return changed

    def _row_error(self, username, user_row, message, field, value):
        return {
            "row": user_row["position"],
            "username": username,
            "message": message,
            "field": field,
            "value": value,
        }

    def _existing_user(self, username, user_row, values, claimed_usernames):
        user_obj = FacilityUser.all_objects.get(
            id=values["uuid"], facility=self.default_facility
        )
        restoring = user_obj.date_deleted is not None
        # If user was soft-deleted, un-delete them
        if restoring:
            user_obj.date_deleted = None
        stored_username = user_obj.username
        changed = self.compare_fields(user_obj, values)
        # any change to a user also saves their username normalized
        saved_username = FacilityUser.normalize_username(username)
        renamed = changed and stored_username != saved_username
        # another row may be saving the same username
        clashes = False
        if changed and saved_username != username:
            clashes = saved_username.lower() in claimed_usernames
            claimed_usernames.add(saved_username.lower())
        # check for duplicated username in the facility
        if clashes or (
            (restoring or renamed)
            and FacilityUser.objects.is_username_taken(
                saved_username, self.default_facility, exclude_user=user_obj
            )
        ):
            error = self._row_error(
                username,
                user_row,
                MESSAGES[DUPLICATED_USERNAME],
                "USERNAME",
                values["username"],
            )
            return user_obj, changed, error
        return user_obj, changed, None

    def _new_user(self, username, user_row, values):
        if values["uuid"] != "":
            uuid = user_row[self.header_translation["UUID"]]
            return None, self._row_error(
                username,
                user_row,
                MESSAGES[NON_EXISTENT_UUID].format(uuid),
                "UUID",
                uuid,
            )
        # If UUID is not specified, check for a username clash
        if FacilityUser.objects.is_username_taken(username, self.default_facility):
            return None, self._row_error(
                username,
                user_row,
                MESSAGES[DUPLICATED_USERNAME],
                "USERNAME",
                values["username"],
            )
        if not values["password"]:
            return None, self._row_error(
                username, user_row, MESSAGES[REQUIRED_PASSWORD], "PASSWORD", "*"
            )
        user_obj = FacilityUser(username=username, facility=self.default_facility)
        # user_obj.id = user_obj.calculate_uuid()  # Morango does not work properly with this
        for field in values:
            if values[field]:
                setattr(user_obj, field, values[field])
        return user_obj, None

    def _model_errors(self, username, user_row, user_obj):
        try:
            user_obj.full_clean()
        except ValidationError as e:
            return [
                self._row_error(
                    username,
                    user_row,
                    messages[0],
                    field,
                    getattr(user_obj, field, None),
                )
                for field, messages in e.message_dict.items()
            ]
        return []

    def build_users_objects(self, users, users_roles):
        new_users = []
        update_users = []
        saved_users = {}
        keeping_users = {}
        users_kinds = []
        rejected_usernames = set()
        per_line_errors = []
        users_uuid = [
            UUID(u[self.header_translation["UUID"]]).hex
            for u in users.values()
            if u[self.header_translation["UUID"]]
        ]
        existing_users = (
            FacilityUser.all_objects.filter(facility=self.default_facility)
            .filter(id__inline_in=users_uuid)
            .values_list("id", flat=True)
        )
        existing_kinds = defaultdict(set)
        for user_id, kind in Role.objects.filter(
            collection=self.default_facility, user_id__inline_in=users_uuid
        ).values_list("user_id", "kind"):
            existing_kinds[user_id].add(kind)

        # usernames that rows are keyed by and would be saved under
        claimed_usernames = {
            name.lower()
            for name in users
            if name == FacilityUser.normalize_username(name)
        }

        # creating and validating the users takes 90% of the time
        progress = (100 / self.number_lines) * 0.9
        for username, user_row in users.items():
            self.progress_update(progress)
            values = self.get_field_values(user_row)
            existing = values["uuid"] in existing_users
            if existing:
                user_obj, changed, error = self._existing_user(
                    username, user_row, values, claimed_usernames
                )
            else:
                user_obj, error = self._new_user(username, user_row, values)
                changed = not error
            if error:
                errors = [error]
            elif changed:
                # full_clean validates the username before it normalizes it
                user_obj.username = FacilityUser.normalize_username(username)
                errors = self._model_errors(username, user_row, user_obj)
            else:
                errors = []
            if errors:
                per_line_errors += errors
                rejected_usernames.add(username)
                continue
            kinds = users_roles.get(username, [])
            if existing:
                keeping_users[username] = user_obj
                changed = changed or set(kinds) != existing_kinds[user_obj.id]
            if changed:
                (update_users if existing else new_users).append(user_obj)
                saved_users[username] = user_obj
                users_kinds.append((user_obj, kinds))

        return (
            new_users,
            update_users,
            saved_users,
            keeping_users,
            users_kinds,
            rejected_usernames,
            per_line_errors,
        )

    def db_validate_list(self, db_list):
        errors = []
        for obj in db_list:
            try:
                obj.full_clean()
            except ValidationError as e:
                for message in e.message_dict:
                    error = {
                        "row": str(obj),
                        "message": e.message_dict[message][0],
                        "field": message,
                        "value": vars(obj)[message],
                    }
                    errors.append(error)

        return errors

    def build_classes_objects(self, classes, rejected_usernames):
        """
        Using current database info, builds the list of classes to be
        updated or created.
        It also returns an updated classes list, using the case insensitive
        names of the classes that were already in the database
        `classes` - Tuple containing two dictionaries: enrolled classes + assigned classes
        Returns:
        new_classes - List of database objects of classes to be created
        update_classes - List of database objects of classes to be updated
        fixed_classes - Same original classes tuple, but with the names normalized

        """
        new_classes = []
        update_classes = []
        total_classes = {*classes[0], *classes[1]}
        existing_classes = (
            Classroom.objects.filter(parent=self.default_facility)
            # .filter(name__in=total_classes)  # can't be done if classes names are case insensitive
            .values_list("name", flat=True)
        )

        normalized_name_existing = {c.lower(): c for c in existing_classes}
        for classroom in total_classes:
            if classroom.lower() in normalized_name_existing:
                real_name = normalized_name_existing[classroom.lower()]
                class_obj = Classroom.objects.get(
                    name=real_name, parent=self.default_facility
                )
                update_classes.append(class_obj)
                if real_name != classroom:
                    if classroom in classes[0]:
                        classes[0][real_name] = classes[0].pop(classroom)
                    if classroom in classes[1]:
                        classes[1][real_name] = classes[1].pop(classroom)
            elif rejected_usernames.issuperset(
                classes[0].get(classroom, []) + classes[1].get(classroom, [])
            ):
                classes[0].pop(classroom, None)
                classes[1].pop(classroom, None)
            else:
                class_obj = Classroom(name=classroom, parent=self.default_facility)
                class_obj.id = class_obj.calculate_uuid()
                new_classes.append(class_obj)
        self.progress_update(1)
        return (new_classes, update_classes, classes)

    def get_number_lines(self, local_filepath=None, storage_filepath=None):
        try:
            with open_csv_for_reading(
                local_filepath=local_filepath, storage_filepath=storage_filepath
            ) as f:
                number_lines = len(f.readlines())
        except (ValueError, FileNotFoundError, csv.Error) as e:
            number_lines = None
            self.append_error(MESSAGES[FILE_READ_ERROR].format(e))
        return number_lines

    def get_delete(self, listed_user_ids, update_classes):
        if not self.delete:
            return ([], [])
        users_not_to_delete = list(listed_user_ids)
        admins = self.default_facility.get_admins()
        users_not_to_delete += admins.values_list("id", flat=True)
        if self.userid:
            users_not_to_delete.append(self.userid)
        users_to_delete = FacilityUser.all_objects.filter(
            facility=self.default_facility
        ).exclude(id__inline_in=users_not_to_delete)
        # Classes not included in the csv will be cleared of users,
        # but not deleted to keep possible lessons and quizzes created for them:
        classes_not_to_clear = [c.id for c in update_classes]
        classes_to_clear = (
            Classroom.objects.filter(parent=self.default_facility)
            .exclude(id__inline_in=classes_not_to_clear)
            .values_list("id", flat=True)
        )

        return (users_to_delete, classes_to_clear)

    def delete_users(self, users):
        for user in users:
            user.delete(hard_delete=True)

    def clear_classes(self, classes):
        for classroom in classes:
            Membership.objects.filter(collection=classroom).delete()

    def get_user(self, username, users):
        user = users.get(username, None)
        if not user:  # the user has not been created nor updated:
            user = FacilityUser.all_objects.get(
                username=username, facility=self.default_facility
            )
        return user

    def add_classes_memberships(self, classes, users, db_classes):
        enrolled = classes[0]
        assigned = classes[1]
        classes = {k.name: k for k in db_classes}

        for classroom in enrolled:
            db_class = classes[classroom]
            for username in enrolled[classroom]:
                # db validation might have rejected a csv validated user:
                if username in users:
                    user = self.get_user(username, users)
                    if not user.is_member_of(db_class):
                        db_class.add_member(user)
        for classroom in assigned:
            db_class = classes[classroom]
            for username in assigned[classroom]:
                # db validation might have rejected a csv validated user:
                if username in users:
                    user = self.get_user(username, users)
                    db_class.add_coach(user)

    def set_facility_roles(self, users_kinds):
        for user, kinds in users_kinds:
            for kind in kinds:
                self.default_facility.add_role(user, kind)
            stale_roles = user.roles.filter(collection=self.default_facility).exclude(
                kind__in=kinds
            )
            if kinds:
                # Morango syncs a deleted record as deleted even if it is recreated
                # before the next serialization.
                stale_roles.delete()
            else:
                for role in stale_roles:
                    role.delete()

    def removes_own_admin_role(self, users_kinds):
        return self.userid is not None and any(
            user.id == self.userid
            and role_kinds.ADMIN not in kinds
            and not user.is_superuser
            for user, kinds in users_kinds
        )

    def exit_if_error(self):
        if self.overall_error:
            classes_report = {"created": 0, "updated": 0, "cleared": 0}
            users_report = {"created": 0, "updated": 0, "deleted": 0}
            if self.job:
                self.job.extra_metadata["overall_error"] = self.overall_error
                self.job.extra_metadata["per_line_errors"] = 0
                self.job.extra_metadata["classes"] = classes_report
                self.job.extra_metadata["users"] = users_report
                self.job.extra_metadata["filename"] = ""
                self.job.save_meta()
            raise BulkUserImportError(f"File errors: {self.overall_error}")
        return

    def remove_memberships(self, users, enrolled, assigned, db_classes):
        class_ids = {c.name: c.id for c in db_classes}
        users_enrolled = reverse_dict(enrolled)
        users_assigned = reverse_dict(assigned)
        for username, user in users.items():
            # enrolled:
            to_remove = user.memberships.filter(collection__kind=CLASSROOM)
            if username in users_enrolled:
                to_remove.exclude(
                    collection_id__inline_in=[
                        class_ids[name] for name in users_enrolled[username]
                    ]
                ).delete()
            else:
                to_remove.delete()

            # assigned:
            to_remove = user.roles.filter(collection__kind=CLASSROOM)
            if username in users_assigned:
                to_remove.exclude(
                    collection_id__inline_in=[
                        class_ids[name] for name in users_assigned[username]
                    ]
                ).delete()
            else:
                to_remove.delete()

    def write_error_report(self, per_line_errors):
        if not self.errorlines:
            return
        with open(self.errorlines, "w", encoding="utf-8") as report:
            for line in per_line_errors:
                report.write(f"{line}\n")

    def output_messages(self, per_line_errors, classes_report, users_report):
        if self.job:
            self.job.extra_metadata["overall_error"] = self.overall_error
            self.job.extra_metadata["per_line_errors"] = per_line_errors
            self.job.extra_metadata["classes"] = classes_report
            self.job.extra_metadata["users"] = users_report
            self.job.extra_metadata["filename"] = ntpath.basename(self.filepath)
            self.job.save_meta()
        else:
            logger.info("File errors: %s", self.overall_error)
            logger.info("Data errors: %s", per_line_errors)
            logger.info("Classes report: %s", classes_report)
            logger.info("Users report: %s", users_report)

    def run(self):
        # set language for the translation of the messages
        with translation.override(self.locale):
            self._run()

    def validate_options(self):
        if self.userid is not None:
            try:
                self.userid = UUID(str(self.userid)).hex
            except ValueError:
                self.append_error(
                    translation.gettext("Invalid user ID: {user_id!r}").format(
                        user_id=self.userid
                    )
                )
                self.exit_if_error()

        try:
            self.default_facility = get_bulk_user_facility(
                self.facility_id, BulkUserImportError
            )
        except BulkUserImportError as error:
            self.append_error(error)
            self.exit_if_error()

    def _run(self):
        self.overall_error = []
        self.validate_options()

        storage_filepath = None
        local_filepath = None

        if self.use_storage:
            storage_filepath = self.filepath
        else:
            local_filepath = os.path.join(os.getcwd(), self.filepath)

        # initialize stats data structures:
        db_new_classes = []
        db_update_classes = []
        classes_to_clear = []
        db_new_users = []
        db_update_users = []
        users_to_delete = []
        per_line_errors = []

        self.number_lines = self.get_number_lines(
            storage_filepath=storage_filepath, local_filepath=local_filepath
        )
        self.exit_if_error()

        with self.start_progress(total=100) as self.progress_update:
            try:
                with open_csv_for_reading(
                    local_filepath=local_filepath, storage_filepath=storage_filepath
                ) as f:
                    reader = csv.DictReader(f, strict=True)
                    self.validate_csv_header(reader.fieldnames)
                    self.exit_if_error()
                    self.progress_update(1)
                    (
                        per_line_errors,
                        classes,
                        users,
                        roles,
                        listed_user_ids,
                    ) = csv_values_validation(
                        reader, self.header_translation, self.default_facility
                    )
            except (ValueError, FileNotFoundError, csv.Error) as e:
                self.append_error(MESSAGES[FILE_READ_ERROR].format(e))
                self.exit_if_error()
            (
                db_new_users,
                db_update_users,
                saved_users,
                keeping_users,
                users_kinds,
                rejected_usernames,
                more_line_errors,
            ) = self.build_users_objects(users, reverse_dict(roles))
            per_line_errors += more_line_errors
            self.update_job_metadata(
                removes_own_admin_role=self.removes_own_admin_role(users_kinds)
            )
            (
                db_new_classes,
                db_update_classes,
                fixed_classes,
            ) = self.build_classes_objects(classes, rejected_usernames)
            classes = fixed_classes
            users_to_delete, classes_to_clear = self.get_delete(
                listed_user_ids, db_update_classes
            )
            # progress = 91%
            per_line_errors += self.db_validate_list(db_new_classes)
            per_line_errors += self.db_validate_list(db_update_classes)

            for line in per_line_errors:
                line["message"] = str(line["message"])
            self.write_error_report(per_line_errors)

            if not self.dryrun:
                self.delete_users(users_to_delete)
                # clear users from classes not included in the csv:
                Membership.objects.filter(collection__in=classes_to_clear).exclude(
                    user_id__inline_in=listed_user_ids
                ).delete()

                # bulk_create and bulk_update are not possible with current Morango:
                db_users = db_new_users + db_update_users
                for user in db_users:
                    user.save()

                db_created_classes = []
                for classroom in db_new_classes:
                    created_class = Classroom.objects.create(
                        name=classroom.name, parent=classroom.parent
                    )

                    db_created_classes.append(created_class)
                # hack to get ids created by Morango:
                db_new_classes = db_created_classes

                db_classes = db_new_classes + db_update_classes
                self.remove_memberships(
                    keeping_users, classes[0], classes[1], db_classes
                )
                # assign roles to users:
                self.set_facility_roles(users_kinds)
                self.add_classes_memberships(classes, saved_users, db_classes)
            classes_report = {
                "created": len(db_new_classes),
                "updated": len(db_update_classes),
                "cleared": len(classes_to_clear),
            }
            users_report = {
                "created": len(db_new_users),
                "updated": len(db_update_users),
                "deleted": len(users_to_delete),
            }

            self.output_messages(
                per_line_errors,
                classes_report,
                users_report,
            )
