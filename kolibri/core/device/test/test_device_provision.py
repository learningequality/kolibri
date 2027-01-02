import json
import os
import tempfile
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management import CommandError
from django.test import TestCase
from parameterized import parameterized

from kolibri.core.auth.constants.facility_presets import mappings
from kolibri.core.auth.constants.facility_presets import presets
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import setup_device
from kolibri.core.device.utils import create_facility
from kolibri.core.device.utils import device_provisioned
from kolibri.core.device.utils import LANDING_PAGE_LEARN
from kolibri.core.device.utils import provision_device
from kolibri.core.device.utils import provision_from_file
from kolibri.core.device.utils import setup_device_and_facility
from kolibri.utils import main
from kolibri.utils.tests.helpers import override_option

from ..models import DeviceSettings


class DeviceProvisionTestCase(TestCase):
    """
    Tests for functions used in provisiondevice command.
    """

    def setUp(self):
        clear_process_cache()

    def test_create_facility(self):
        create_facility(facility_name="test")
        self.assertTrue(Facility.objects.filter(name="test").exists())

    def test_create_facility_set_preset(self):
        preset = next(iter(presets.keys()))
        facility = create_facility(facility_name="test", preset=preset)
        dataset_data = mappings[preset]
        for key, value in dataset_data.items():
            self.assertEqual(getattr(facility.dataset, key), value)

    def test_no_facility_return_default(self):
        setup_device()
        default_facility = Facility.get_default_facility()
        self.assertIsNotNone(default_facility)

    def test_setup_device_and_facility__no_facility_creation(self):
        setup_device_and_facility(None, None, None, None, {}, None, None)
        self.assertEqual(Facility.objects.all().count(), 0)

    def test_create_device_settings_provisioned(self):
        facility = Facility.objects.create(name="Test")
        provision_device(language_id="en", default_facility=facility)
        self.assertTrue(DeviceSettings.objects.get().is_provisioned)

    def test_create_device_settings_incomplete_provisioning(self):
        facility = Facility.objects.create(name="Test")
        provision_device(
            language_id="en", default_facility=facility, is_provisioned=False
        )
        self.assertFalse(DeviceSettings.objects.get().is_provisioned)

    def test_create_device_settings_language(self):
        facility = Facility.objects.create(name="Test")
        provision_device(language_id="en", default_facility=facility)
        self.assertEqual(DeviceSettings.objects.get().language_id, "en")

    def test_create_device_settings_default_facility(self):
        facility = Facility.objects.create(name="Test")
        provision_device(language_id="en", default_facility=facility)
        self.assertEqual(DeviceSettings.objects.get().default_facility, facility)


class DeviceProvisionCommandTestCase(TestCase):
    """
    Tests for provisiondevice command.
    """

    def setUp(self):
        clear_process_cache()
        self.preset = next(iter(presets.keys()))
        call_command(
            "provisiondevice",
            facility="test",
            superusername="testuser",
            superuserpassword="test",
            preset=self.preset,
            language_id="en",
        )

    def test_create_facility(self):
        self.assertTrue(Facility.objects.filter(name="test").exists())

    def test_create_facility_set_preset(self):
        default_facility = Facility.get_default_facility()
        dataset_data = mappings[self.preset]
        for key, value in dataset_data.items():
            self.assertEqual(getattr(default_facility.dataset, key), value)

    def test_create_super_user(self):
        self.assertTrue(FacilityUser.objects.get(username="testuser").is_superuser)

    def test_create_device_settings_provisioned(self):
        self.assertTrue(DeviceSettings.objects.get().is_provisioned)

    def test_create_device_settings_language(self):
        self.assertEqual(DeviceSettings.objects.get().language_id, "en")

    def test_create_device_settings_default_facility(self):
        default_facility = Facility.get_default_facility()
        self.assertEqual(
            DeviceSettings.objects.get().default_facility, default_facility
        )


class DeviceProvisionCommandValidationTestCase(TestCase):
    """
    Tests that provisiondevice checks settings before changing anything.
    """

    def setUp(self):
        clear_process_cache()

    def provision(self, **options):
        options = {
            "facility": "Test",
            "superusername": "admin",
            "superuserpassword": "password",
            "preset": next(iter(presets.keys())),
            "language_id": "en",
            "interactive": False,
            **options,
        }
        call_command("provisiondevice", **options)

    @parameterized.expand(
        [
            ("not_an_object", ["landing_page"], "Device settings"),
            ("wrong_type", {"allow_guest_access": "maybe"}, "allow_guest_access"),
            ("invalid_value", {"landing_page": "bogus"}, "landing_page"),
            (
                "not_for_provisioning",
                {"enable_automatic_download": False},
                "enable_automatic_download",
            ),
        ]
    )
    def test_invalid_device_settings(self, _, device_settings, field):
        with self.assertRaisesRegex(CommandError, field):
            self.provision(device_settings=device_settings)
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())

    @parameterized.expand(
        [
            ("not_an_object", ["learner_can_sign_up"], "Facility settings"),
            ("wrong_type", {"learner_can_sign_up": ["yes"]}, "learner_can_sign_up"),
            ("invalid_value", {"learner_can_sign_up": "maybe"}, "learner_can_sign_up"),
            (
                "incompatible_values",
                {
                    "learner_can_edit_password": True,
                    "learner_can_login_with_no_password": True,
                },
                "learner_can_login_with_no_password",
            ),
        ]
    )
    def test_invalid_facility_settings(self, _, facility_settings, field):
        with self.assertRaisesRegex(CommandError, field):
            self.provision(facility_settings=facility_settings)
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())

    def test_valid_settings(self):
        self.provision(
            device_settings={"landing_page": LANDING_PAGE_LEARN, "name": "My Device"},
            facility_settings={"learner_can_sign_up": False},
        )
        device_settings = DeviceSettings.objects.get()
        self.assertEqual(device_settings.landing_page, LANDING_PAGE_LEARN)
        self.assertEqual(device_settings.name, "My Device")
        self.assertFalse(Facility.objects.get().dataset.learner_can_sign_up)

    @parameterized.expand(
        [
            ("option_only", "en", {}, "en"),
            ("settings_only", None, {"language_id": "es-es"}, "es-es"),
            ("option_overrides_settings", "en", {"language_id": "es-es"}, "en"),
            ("neither", None, {}, None),
        ]
    )
    def test_language(self, _, language_id, device_settings, expected):
        self.provision(language_id=language_id, device_settings=device_settings)
        self.assertEqual(DeviceSettings.objects.get().language_id, expected)

    @parameterized.expand(
        [
            ("blank_facility", {"facility": ""}, "facility name"),
            ("long_facility", {"facility": "a" * 101}, "facility name"),
            ("username", {"superusername": "bad name"}, "superuser username"),
            ("password", {"superuserpassword": "a" * 129}, "superuser password"),
        ]
    )
    def test_invalid_names_and_password(self, _, options, field):
        with self.assertRaisesRegex(CommandError, field):
            self.provision(**options)
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())

    def test_existing_superuser_username(self):
        facility = Facility.objects.create(name="Test")
        user = FacilityUser.objects.create(username="admin", facility=facility)
        self.provision(superusername="Admin")
        self.assertTrue(device_provisioned())
        self.assertEqual(FacilityUser.objects.get(), user)

    def test_provisioned_device_without_facility(self):
        provision_device(language_id="en")
        with self.assertRaisesRegex(CommandError, "already been provisioned"):
            self.provision(facility=None)

    def test_provisioned_device(self):
        self.provision()
        with self.assertRaisesRegex(CommandError, "already been provisioned"):
            self.provision(facility="Other")
        self.assertFalse(Facility.objects.filter(name="Other").exists())


class DeviceProvisionFileTestCase(TestCase):
    """
    Tests for provisioning a device from a JSON file.
    """

    @classmethod
    def setUpTestData(cls):
        clear_process_cache()
        file_handle, file_path = tempfile.mkstemp(suffix=".json")
        os.close(file_handle)
        cls.provision_file = file_path
        cls.provisioning = {
            "facility_name": "My Facility",
            "facility_settings": {
                "learner_can_edit_username": False,
                "learner_can_edit_name": False,
                "learner_can_edit_password": False,
                "learner_can_sign_up": False,
                "learner_can_delete_account": False,
                "learner_can_login_with_no_password": False,
                "show_download_button_in_learn": False,
            },
            "device_settings": {
                "language_id": "en",
                "landing_page": LANDING_PAGE_LEARN,
                "allow_guest_access": False,
                "allow_peer_unlisted_channel_import": False,
                "allow_learner_unassigned_resource_access": False,
                "name": "My Device",
                "allow_other_browsers_to_connect": False,
            },
            "superuser": {"username": "provisioned_superuser", "password": "password"},
        }
        with open(cls.provision_file, "w", encoding="utf-8") as f:
            json.dump(cls.provisioning, f)
        provision_from_file(cls.provision_file)

    def test_create_facility(self):
        self.assertTrue(
            Facility.objects.filter(name=self.provisioning["facility_name"]).exists()
        )

    def test_create_facility_set_settings(self):
        default_facility = Facility.get_default_facility()
        dataset_data = self.provisioning["facility_settings"]
        for key, value in dataset_data.items():
            self.assertEqual(getattr(default_facility.dataset, key), value)

    def test_create_super_user(self):
        self.assertTrue(
            FacilityUser.objects.get(
                username=self.provisioning["superuser"]["username"]
            ).is_superuser
        )

    def test_create_device_set_settings(self):
        device_settings = DeviceSettings.objects.get()
        dataset_data = self.provisioning["device_settings"]
        for key, value in dataset_data.items():
            self.assertEqual(getattr(device_settings, key), value)

    def test_create_device_settings_provisioned(self):
        self.assertTrue(DeviceSettings.objects.get().is_provisioned)

    def test_create_device_settings_default_facility(self):
        default_facility = Facility.get_default_facility()
        self.assertEqual(
            DeviceSettings.objects.get().default_facility, default_facility
        )

    def test_file_removed(self):
        self.assertFalse(os.path.exists(self.provision_file))


class DeviceProvisionFileUnhappyTestCase(TestCase):
    """
    Tests for provisioning a device from a JSON file.
    To ensure that validation errors are appropriately thrown.
    """

    def setUp(self):
        file_handle, file_path = tempfile.mkstemp(suffix=".json")
        os.close(file_handle)
        self.provision_file = file_path
        self.provisioning = {
            "facility_name": "My Facility",
            "facility_settings": {
                "learner_can_edit_username": False,
                "learner_can_edit_name": False,
                "learner_can_edit_password": False,
                "learner_can_sign_up": False,
                "learner_can_delete_account": False,
                "learner_can_login_with_no_password": False,
                "show_download_button_in_learn": False,
            },
            "device_settings": {
                "language_id": "en",
                "landing_page": LANDING_PAGE_LEARN,
                "allow_guest_access": False,
                "allow_peer_unlisted_channel_import": False,
                "allow_learner_unassigned_resource_access": False,
                "name": "My Device",
                "allow_other_browsers_to_connect": False,
            },
            "superuser": {"username": "provisioned_superuser", "password": "password"},
        }

    def provision(self):
        clear_process_cache()
        with open(self.provision_file, "w", encoding="utf-8") as f:
            json.dump(self.provisioning, f)
        provision_from_file(self.provision_file)

    def test_provisioned_raises_error(self):
        facility = Facility.objects.create(name="Test")
        provision_device(language_id="en", default_facility=facility)
        with self.assertRaises(ValidationError):
            self.provision()

    def test_nofile_raises_error(self):
        with self.assertRaises(ValidationError):
            provision_from_file("non-existent-file.json")

    def test_bad_device_settings_raises_error(self):
        self.provisioning["device_settings"]["not_a_setting"] = False
        with self.assertRaises(ValidationError):
            self.provision()

    def test_bad_facility_settings_raises_error(self):
        self.provisioning["facility_settings"]["not_a_setting"] = False
        with self.assertRaises(ValidationError):
            self.provision()

    @parameterized.expand(
        [
            (
                "device_settings_not_an_object",
                "device_settings",
                ["name"],
                "Device settings must be a JSON object",
            ),
            (
                "device_setting_wrong_type",
                "device_settings",
                {"allow_guest_access": "maybe"},
                "allow_guest_access",
            ),
            (
                "device_setting_invalid_value",
                "device_settings",
                {"landing_page": "bogus"},
                "landing_page",
            ),
            (
                "device_setting_unsupported_language",
                "device_settings",
                {"language_id": "xx"},
                "language_id",
            ),
            (
                "device_name_not_a_string",
                "device_settings",
                {"name": ["My Device"]},
                "'name'",
            ),
            (
                "device_setting_not_for_provisioning",
                "device_settings",
                {"enable_automatic_download": False},
                "enable_automatic_download",
            ),
            (
                "facility_settings_not_an_object",
                "facility_settings",
                ["learner_can_sign_up"],
                "Facility settings must be a JSON object",
            ),
            (
                "facility_setting_wrong_type",
                "facility_settings",
                {"learner_can_sign_up": ["yes"]},
                "learner_can_sign_up",
            ),
            (
                "facility_setting_invalid_value",
                "facility_settings",
                {"learner_can_sign_up": "maybe"},
                "learner_can_sign_up",
            ),
            (
                "facility_settings_incompatible_values",
                "facility_settings",
                {
                    "learner_can_edit_password": True,
                    "learner_can_login_with_no_password": True,
                },
                "learner_can_login_with_no_password",
            ),
            ("facility_name_not_a_string", "facility_name", ["New"], "facility name"),
            ("superuser_not_an_object", "superuser", None, "superuser"),
            (
                "superuser_username_invalid",
                "superuser",
                {"username": "bad name", "password": "password"},
                "superuser username",
            ),
            (
                "superuser_password_not_a_string",
                "superuser",
                {"username": "admin", "password": 123},
                "superuser password",
            ),
            ("unknown_preset", "preset", "bogus", "preset"),
        ]
    )
    def test_invalid_input_raises_error(self, _, key, value, field):
        self.provisioning[key] = value
        with self.assertRaisesRegex(ValidationError, field):
            self.provision()
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())

    def test_file_not_an_object_raises_error(self):
        self.provisioning = []
        with self.assertRaisesRegex(ValidationError, "JSON object"):
            self.provision()
        self.assertFalse(device_provisioned())


class AutomaticProvisionTestCase(TestCase):
    """
    Tests that a provisioning file that can't be used doesn't stop Kolibri
    from starting.
    """

    def setUp(self):
        clear_process_cache()
        file_handle, self.provision_file = tempfile.mkstemp(suffix=".json")
        os.close(file_handle)
        self.addCleanup(os.remove, self.provision_file)

    @parameterized.expand(
        [
            (
                "invalid_setting",
                {"device_settings": {"landing_page": "bogus"}},
                "landing_page",
            ),
            ("superuser_not_an_object", {"superuser": None}, "superuser"),
            (
                "superuser_username_invalid",
                {
                    "facility_name": "Test",
                    "superuser": {"username": "bad name", "password": "password"},
                },
                "superuser username",
            ),
            ("unknown_preset", {"facility_name": "Test", "preset": "bogus"}, "preset"),
        ]
    )
    def test_startup_logs_error_and_continues(self, _, provisioning, logged):
        with open(self.provision_file, "w", encoding="utf-8") as f:
            json.dump(provisioning, f)
        with override_option("Paths", "AUTOMATIC_PROVISION_FILE", self.provision_file):
            with self.assertLogs("kolibri.utils.main", "ERROR") as logs:
                main._upgrades_after_django_setup(False, None)
        self.assertIn(logged, "\n".join(logs.output))
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())
        self.assertTrue(os.path.exists(self.provision_file))

    def test_startup_logs_unexpected_error_and_continues(self):
        with override_option("Paths", "AUTOMATIC_PROVISION_FILE", self.provision_file):
            with mock.patch.object(
                main, "provision_from_file", side_effect=RuntimeError("Unexpected")
            ), self.assertLogs("kolibri.utils.main", "ERROR") as logs:
                main._upgrades_after_django_setup(False, None)
        self.assertIsInstance(logs.records[0].exc_info[1], RuntimeError)
        self.assertFalse(device_provisioned())

    def test_startup_error_after_saving_settings_leaves_device_unprovisioned(self):
        with open(self.provision_file, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "facility_name": "Test",
                    "superuser": {"username": "admin", "password": "password"},
                },
                f,
            )

        def fail(*args, **kwargs):
            self.assertTrue(device_provisioned())
            raise RuntimeError("Unexpected")

        with override_option("Paths", "AUTOMATIC_PROVISION_FILE", self.provision_file):
            with mock.patch.object(
                FacilityUser.objects, "create_superuser", side_effect=fail
            ), self.assertLogs("kolibri.utils.main", "ERROR") as logs:
                main._upgrades_after_django_setup(False, None)
        self.assertIsInstance(logs.records[0].exc_info[1], RuntimeError)
        self.assertFalse(device_provisioned())
        self.assertFalse(Facility.objects.exists())
        self.assertTrue(os.path.exists(self.provision_file))


class DeviceProvisionFileEncodingTestCase(TestCase):
    """
    Provisioning files are UTF-8, whatever the system locale, and may start with
    a byte order mark, as Windows Notepad writes them.
    """

    device_name = "École Vidéos"

    def setUp(self):
        clear_process_cache()
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.provision_file = os.path.join(directory.name, "provision.json")

    def write(self, data):
        with open(self.provision_file, "w", encoding="utf-8-sig") as f:
            json.dump(data, f, ensure_ascii=False)

    def test_provision_from_file_reads_a_byte_order_mark(self):
        self.write(
            {
                "facility_name": "Test",
                "device_settings": {"language_id": "en", "name": self.device_name},
            }
        )

        provision_from_file(self.provision_file)

        self.assertEqual(DeviceSettings.objects.get().name, self.device_name)

    def test_provisiondevice_names_a_file_that_is_not_utf_8(self):
        with open(self.provision_file, "w", encoding="cp1252") as f:
            json.dump({"name": self.device_name}, f, ensure_ascii=False)

        with self.assertRaises(CommandError) as context:
            call_command("provisiondevice", "--device_settings", self.provision_file)

        self.assertIn(
            f"The file '{self.provision_file}' is not encoded as UTF-8",
            str(context.exception),
        )

    def test_provisiondevice_reads_a_byte_order_mark(self):
        self.write({"name": self.device_name})

        call_command(
            "provisiondevice",
            "--device_settings",
            self.provision_file,
            facility="test",
            superusername="testuser",
            superuserpassword="test",
            preset=next(iter(presets.keys())),
            language_id="en",
        )

        self.assertEqual(DeviceSettings.objects.get().name, self.device_name)
