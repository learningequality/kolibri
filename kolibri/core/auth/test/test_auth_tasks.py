import datetime
import json
import os
from unittest.mock import Mock
from unittest.mock import patch
from uuid import uuid4

import pytz
from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from morango.models import SyncSession
from morango.models import TransferSession
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from kolibri.core.auth.constants.morango_sync import PROFILE_FACILITY_DATA
from kolibri.core.auth.constants.morango_sync import State as FacilitySyncState
from kolibri.core.auth.errors import BulkUserImportError
from kolibri.core.auth.errors import DeviceNotProvisionedError
from kolibri.core.auth.errors import FacilityLookupError
from kolibri.core.auth.errors import MissingSyncCredentialsError
from kolibri.core.auth.errors import SyncError
from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityDataset
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.tasks import cleanup_expired_deleted_users
from kolibri.core.auth.tasks import cleanupsync
from kolibri.core.auth.tasks import CleanUpSyncsValidator
from kolibri.core.auth.tasks import DataPortalSyncJobValidator
from kolibri.core.auth.tasks import deletefacility
from kolibri.core.auth.tasks import enqueue_automatic_kdp_sync
from kolibri.core.auth.tasks import enqueue_soud_sync_processing
from kolibri.core.auth.tasks import exportuserstocsv
from kolibri.core.auth.tasks import importusersfromcsv
from kolibri.core.auth.tasks import ImportUsersFromCSVValidator
from kolibri.core.auth.tasks import kdp_sync_job_id
from kolibri.core.auth.tasks import peer_sync_job_id
from kolibri.core.auth.tasks import PeerFacilityImportJobValidator
from kolibri.core.auth.tasks import PeerFacilitySyncJobValidator
from kolibri.core.auth.tasks import peeruserimport
from kolibri.core.auth.tasks import soud_sync_processing
from kolibri.core.auth.tasks import SyncJobValidator
from kolibri.core.auth.utils.bulk_export import (
    CSV_EXPORT_FILENAMES as USER_CSV_EXPORT_FILENAMES,
)
from kolibri.core.device.models import DevicePermissions
from kolibri.core.device.models import DeviceSettings
from kolibri.core.discovery.models import NetworkLocation
from kolibri.core.discovery.utils.network.errors import NetworkClientError
from kolibri.core.discovery.utils.network.errors import NetworkLocationNotFound
from kolibri.core.discovery.utils.network.errors import ResourceGoneError
from kolibri.core.storage import private_storage
from kolibri.core.tasks.exceptions import JobRunning
from kolibri.core.tasks.job import Job
from kolibri.core.tasks.job import State
from kolibri.core.tasks.main import job_storage
from kolibri.core.tasks.models import Job as ORMJob

from .helpers import clear_process_cache
from .helpers import create_superuser
from .helpers import provision_device

DUMMY_PASSWORD = "password"

fake_job_defaults = {
    "job_id": None,
    "facility_id": None,
    "state": None,
    "exception": "",
    "traceback": "",
    "percentage_progress": 0,
    "cancellable": False,
    "args": (),
    "kwargs": {},
    "extra_metadata": {},
    "func": "",
}


def fake_job(**kwargs):
    fake_data = fake_job_defaults.copy()
    fake_data.update(kwargs)
    return Mock(spec=Job, **fake_data)


class dummy_orm_job_data:
    scheduled_time = datetime.datetime(year=2023, month=1, day=1, tzinfo=pytz.utc)
    repeat = 5
    interval = 8600
    retry_interval = 5
    max_retries = 3
    last_finished_state = None
    last_finished_time = None


def fake_orm_job(**kwargs):
    data = fake_job_defaults.copy()
    data.update(kwargs)
    saved = {
        "facility_id": data["facility_id"],
        "exception": data["exception"],
        "traceback": data["traceback"],
        "progress": data["percentage_progress"],
        "total_progress": 0,
        "cancellable": data["cancellable"],
        "extra_metadata": data["extra_metadata"],
        "args": list(data["args"]),
        "kwargs": data["kwargs"],
    }
    return Mock(
        spec=ORMJob,
        id=data["job_id"],
        func=data["func"],
        state=data["state"],
        saved_job=json.dumps(saved),
        scheduled_time=dummy_orm_job_data.scheduled_time,
        repeat=dummy_orm_job_data.repeat,
        interval=dummy_orm_job_data.interval,
        retry_interval=dummy_orm_job_data.retry_interval,
        max_retries=dummy_orm_job_data.max_retries,
        last_finished_state=dummy_orm_job_data.last_finished_state,
        last_finished_time=dummy_orm_job_data.last_finished_time,
    )


@patch("kolibri.core.tasks.viewsets.tasks.job_storage")
class FacilityTasksAPITestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        DeviceSettings.objects.create(is_provisioned=True)
        cls.facility = Facility.objects.create(name="facility")
        cls.superuser = FacilityUser.objects.create(
            username="superuser", facility=cls.facility
        )
        cls.superuser.set_password(DUMMY_PASSWORD)
        cls.superuser.save()
        DevicePermissions.objects.create(user=cls.superuser, is_superuser=True)

    def setUp(self):
        self.client.login(username=self.superuser.username, password=DUMMY_PASSWORD)

    def assertJobResponse(self, job_data, response):
        id = job_data.get("job_id", fake_job_defaults.get("job_id"))
        self.assertEqual(id, response.data.get("id"))

        status = job_data.get("state", fake_job_defaults.get("state"))
        self.assertEqual(status, response.data.get("status"))

        exception = job_data.get("exception", fake_job_defaults.get("exception"))
        self.assertEqual(exception, response.data.get("exception"))

        traceback = job_data.get("traceback", fake_job_defaults.get("traceback"))
        self.assertEqual(traceback, response.data.get("traceback"))

        percentage = job_data.get(
            "percentage_progress", fake_job_defaults.get("percentage_progress")
        )
        self.assertEqual(percentage, response.data.get("percentage"))

        cancellable = job_data.get("cancellable", fake_job_defaults.get("cancellable"))
        self.assertEqual(cancellable, response.data.get("cancellable"))

        cancellable = job_data.get("cancellable", fake_job_defaults.get("cancellable"))
        self.assertEqual(cancellable, response.data.get("cancellable"))

        extra = job_data.get("extra_metadata", fake_job_defaults.get("extra_metadata"))

        self.assertEqual(extra, response.data.get("extra_metadata"))

    def test_list_unprovisioned(self, mock_job_storage):
        mock_job_storage.filter_orm_jobs.return_value = []
        response = self.client.get(reverse("kolibri:core:task-list"), format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_list_provisioned(self, mock_job_storage):
        response = self.client.get(reverse("kolibri:core:task-list"), format="json")
        self.assertEqual(response.status_code, 200)

    def test_startdataportalsync(self, mock_job_storage):
        mock_job_storage.enqueue_job.return_value = 123
        fake_job_data = {
            "job_id": 123,
            "state": "testing",
            "percentage_progress": 42,
            "cancellable": False,
            "extra_metadata": {"this_is_extra": True},
        }
        mock_job_storage.get_orm_job.return_value = fake_orm_job(**fake_job_data)

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            {
                "facility": self.facility.id,
                "facility_name": "my facility name",
                "type": "kolibri.core.auth.tasks.dataportalsync",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertJobResponse(fake_job_data, response)
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].kwargs,
            {
                "facility": self.facility.id,
                "chunk_size": 200,
            },
        )
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].job_id,
            kdp_sync_job_id(self.facility.id),
        )

    def test_startdataportalbulksync(self, mock_job_storage):
        facility2 = Facility.objects.create(name="facility 2")
        facility3 = Facility.objects.create(name="facility 3")
        dataset_ids = [facility2.dataset_id, facility3.dataset_id]
        FacilityDataset.objects.filter(pk__in=dataset_ids).update(registered=True)

        fake_job_data = {
            "job_id": 123,
            "state": "testing",
            "percentage_progress": 42,
            "cancellable": False,
            "extra_metadata": {"this_is_extra": True},
        }
        mock_job_storage.get_orm_job.return_value = fake_orm_job(**fake_job_data)

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            [
                {
                    "facility": facility.id,
                    "type": "kolibri.core.auth.tasks.dataportalsync",
                }
                for facility in [facility2, facility3]
            ],
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(2, mock_job_storage.enqueue_job.call_count)

        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].kwargs,
            {
                "facility": facility2.id,
                "chunk_size": 200,
            },
        )
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].job_id,
            kdp_sync_job_id(facility2.id),
        )
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[1][0][0].kwargs,
            {
                "facility": facility3.id,
                "chunk_size": 200,
            },
        )
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[1][0][0].job_id,
            kdp_sync_job_id(facility3.id),
        )

    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.tasks.validate_and_create_sync_credentials")
    def test_startpeerfacilityimport(
        self,
        validate_and_create_sync_credentials,
        NetworkClient,
        mock_job_storage,
    ):
        device = NetworkLocation.objects.create(
            device_name="test device", base_url="https://some.server.test/extra/stuff"
        )
        extra_metadata = {
            "facility": self.facility.id,
            "sync_state": "PENDING",
            "bytes_sent": 0,
            "bytes_received": 0,
            "facility_name": "",
            "device_name": "",
            "device_id": "",
            "baseurl": "https://some.server.test/extra/stuff",
        }

        mock_job_storage.enqueue_job.return_value = 123
        fake_job_data = {
            "job_id": 123,
            "state": "testing",
            "percentage_progress": 42,
            "cancellable": False,
            "extra_metadata": {"this_is_extra": True},
        }
        fake_job_data["extra_metadata"].update(extra_metadata)
        mock_job_storage.get_orm_job.return_value = fake_orm_job(**fake_job_data)

        req_data = {
            "facility": self.facility.id,
            "type": "kolibri.core.auth.tasks.peerfacilityimport",
            "username": "testuser",
            "password": "testpass",
            "device_id": device.id,
        }

        network_client = NetworkClient.build_for_address.return_value
        network_client.base_url = "https://some.server.test/"

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            req_data,
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertJobResponse(fake_job_data, response)
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].kwargs,
            {
                "baseurl": "https://some.server.test/",
                "facility": self.facility.id,
                "no_push": True,
                "no_provision": True,
                "chunk_size": 200,
            },
        )

    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.tasks.validate_and_create_sync_credentials")
    def test_startpeerfacilitysync(
        self,
        validate_and_create_sync_credentials,
        NetworkClient,
        mock_job_storage,
    ):
        device = NetworkLocation.objects.create(
            device_name="test device", base_url="https://some.server.test/extra/stuff"
        )
        extra_metadata = {
            "facility": self.facility.id,
            "sync_state": "PENDING",
            "bytes_sent": 0,
            "bytes_received": 0,
            "facility_name": "",
            "device_name": "",
            "device_id": "",
            "baseurl": "https://some.server.test/extra/stuff",
        }

        mock_job_storage.enqueue_job.return_value = 123
        fake_job_data = {
            "job_id": 123,
            "state": "testing",
            "percentage_progress": 42,
            "cancellable": False,
            "extra_metadata": {"this_is_extra": True},
        }
        fake_job_data["extra_metadata"].update(extra_metadata)
        mock_job_storage.get_orm_job.return_value = fake_orm_job(**fake_job_data)

        req_data = {
            "facility": self.facility.id,
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "username": "testuser",
            "password": "testpass",
            "device_id": device.id,
        }

        network_client = NetworkClient.build_for_address.return_value
        network_client.base_url = "https://some.server.test/"

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            req_data,
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertJobResponse(fake_job_data, response)

        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].kwargs,
            {
                "baseurl": "https://some.server.test/",
                "facility": self.facility.id,
                "chunk_size": 200,
            },
        )

    def test_startdeletefacility(self, mock_job_storage):
        facility2 = Facility.objects.create(name="facility2")

        extra_metadata = {
            "facility": facility2.id,
            "facility_name": facility2.name,
        }

        mock_job_storage.enqueue_job.return_value = 123
        fake_job_data = {
            "job_id": 123,
            "state": "testing",
            "cancellable": False,
            "extra_metadata": {"this_is_extra": True},
        }
        fake_job_data["extra_metadata"].update(extra_metadata)
        mock_job_storage.get_orm_job.return_value = fake_orm_job(**fake_job_data)

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            {
                "facility": facility2.id,
                "type": "kolibri.core.auth.tasks.deletefacility",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertJobResponse(fake_job_data, response)
        self.assertEqual(
            mock_job_storage.enqueue_job.call_args_list[0][0][0].args,
            (facility2.id,),
        )

    def test_startdeletefacility__not_superuser(self, mock_job_storage):
        facility1 = Facility.objects.create(name="facility1")
        Facility.objects.create(name="facility2")

        user = FacilityUser.objects.create(
            username="notasuperuser", facility=self.facility
        )
        user.set_password(DUMMY_PASSWORD)
        user.save()

        DevicePermissions.objects.create(
            user=user, is_superuser=False, can_manage_content=True
        )
        self.client.logout()
        self.client.login(username=user.username, password=DUMMY_PASSWORD)

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            {
                "facility": facility1.id,
                "type": "kolibri.core.auth.tasks.deletefacility",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_startdeletefacility__facility_member(self, mock_job_storage):
        Facility.objects.create(name="facility2")

        response = self.client.post(
            reverse("kolibri:core:task-list"),
            {
                "facility": self.facility.id,
                "type": "kolibri.core.auth.tasks.deletefacility",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data[0]["metadata"]["message"], "User is member of facility"
        )


class FacilityTaskHelperTestCase(TestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.device = NetworkLocation.objects.create(
            device_name="test_device", base_url="https://some.server.test/"
        )
        cls.facility = Facility.objects.create(name="test_facility")

    def test_validate_no_facility__validation_error(self):
        with self.assertRaises(serializers.ValidationError):
            SyncJobValidator(
                data={"type": "kolibri.core.auth.tasks.peerfacilitysync"}
            ).is_valid(raise_exception=True)

    def test_validate_empty_facility_id__validation_error__empty(self):
        with self.assertRaises(serializers.ValidationError):
            SyncJobValidator(
                data={
                    "type": "kolibri.core.auth.tasks.peerfacilitysync",
                    "facility": "",
                }
            ).is_valid(raise_exception=True)

    def test_validate_non_uuid_facility__validation_error__empty(self):
        with self.assertRaises(serializers.ValidationError):
            SyncJobValidator(
                data={
                    "type": "kolibri.core.auth.tasks.peerfacilitysync",
                    "facility": "not a uuid",
                }
            ).is_valid(raise_exception=True)

    def test_validate_require_sync_session_id_for_resume(self):
        with self.assertRaises(serializers.ValidationError):
            SyncJobValidator(
                data={
                    "type": "kolibri.core.auth.tasks.peerfacilitysync",
                    "facility": self.facility.id,
                    "command": "resumesync",
                }
            ).is_valid(raise_exception=True)

    def test_validated_data(self):
        facility_id = self.facility.id
        validator = SyncJobValidator(
            data={
                "type": "kolibri.core.auth.tasks.peerfacilitysync",
                "facility": facility_id,
            }
        )
        validator.is_valid(raise_exception=True)
        self.assertEqual(
            validator.validated_data["extra_metadata"],
            {
                "facility_id": facility_id,
                "facility_name": self.facility.name,
                "sync_state": FacilitySyncState.PENDING,
                "bytes_sent": 0,
                "bytes_received": 0,
            },
        )

    def test_importusersfromcsv_validator_rejects_csvfilename_outside_temp(self):
        target = private_storage.save("log_export/users.csv", ContentFile(b""))
        self.addCleanup(private_storage.delete, target)
        for csvfilename in (f"../{target}", "..", "."):
            with self.subTest(csvfilename=csvfilename):
                validator = ImportUsersFromCSVValidator(
                    data={
                        "type": "kolibri.core.auth.tasks.importusersfromcsv",
                        "facility": self.facility.id,
                        "locale": "en",
                        "csvfilename": csvfilename,
                    }
                )
                self.assertFalse(validator.is_valid())
                self.assertIn("csvfilename", validator.errors)

    def test_importusersfromcsv_validator_reads_csvfilename_from_temp(self):
        filepath = private_storage.save("temp/users.csv", ContentFile(b""))
        self.addCleanup(private_storage.delete, filepath)
        validator = ImportUsersFromCSVValidator(
            data={
                "type": "kolibri.core.auth.tasks.importusersfromcsv",
                "facility": self.facility.id,
                "locale": "en",
                "csvfilename": os.path.basename(filepath),
            }
        )
        validator.is_valid(raise_exception=True)
        self.assertEqual(validator.validated_data["args"], [filepath])

    def test_dataportalsync_validator_sets_deterministic_job_id(self):
        facility = Facility.objects.create(name="v-fac")
        data = DataPortalSyncJobValidator(data={"type": "x", "facility": facility.id})
        data.is_valid(raise_exception=True)
        self.assertEqual(data.validated_data["job_id"], kdp_sync_job_id(facility.id))

    def test_dataportalsync_validator_resumesync_has_no_deterministic_job_id(self):
        facility = Facility.objects.create(name="v-fac2")
        data = DataPortalSyncJobValidator(
            data={
                "type": "x",
                "facility": facility.id,
                "command": "resumesync",
                "sync_session_id": uuid4().hex,
            }
        )
        data.is_valid(raise_exception=True)
        self.assertNotIn("job_id", data.validated_data)

    @patch("kolibri.core.auth.utils.sync.MorangoProfileController")
    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.utils.sync.get_client_and_server_certs")
    @patch("kolibri.core.auth.utils.sync.get_facility_dataset_id")
    def test_validate_peer_sync_job(
        self,
        get_facility_dataset_id,
        get_client_and_server_certs,
        NetworkClient,
        MorangoProfileController,
    ):
        dataset_id = 456
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
            "username": "tester",
            "password": "mypassword",
        }

        network_client = NetworkClient.build_for_address.return_value
        network_client.base_url = "https://some.server.test/"

        network_connection = Mock()
        controller = MorangoProfileController.return_value
        controller.create_network_connection.return_value = network_connection

        get_facility_dataset_id.return_value = (facility_id, dataset_id)
        get_client_and_server_certs.return_value = None

        expected = {
            "facility_id": facility_id,
            "job_id": peer_sync_job_id(facility_id, self.device.id),
            "args": ["sync"],
            "enqueue_args": {},
            "kwargs": {
                "baseurl": "https://some.server.test/",
                "facility": facility_id,
                "chunk_size": 200,
            },
            "extra_metadata": {
                "baseurl": "https://some.server.test/",
                "facility_id": facility_id,
                "facility_name": self.facility.name,
                "sync_state": "PENDING",
                "bytes_sent": 0,
                "bytes_received": 0,
                "device_name": self.device.device_name,
                "device_id": self.device.id,
            },
        }

        validator = PeerFacilitySyncJobValidator(data=data)
        validator.is_valid(raise_exception=True)
        self.maxDiff = None
        self.assertEqual(expected, validator.validated_data)

        MorangoProfileController.assert_called_with(PROFILE_FACILITY_DATA)
        controller.create_network_connection.assert_called_with(
            "https://some.server.test/"
        )

        get_facility_dataset_id.assert_called_with(
            "https://some.server.test/", identifier=facility_id
        )

        get_client_and_server_certs.assert_called_with(
            None,
            None,
            dataset_id,
            network_connection,
            user_id=None,
            facility_id=facility_id,
        )

    @patch("kolibri.core.auth.utils.sync.MorangoProfileController")
    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.utils.sync.get_client_and_server_certs")
    @patch("kolibri.core.auth.utils.sync.get_facility_dataset_id")
    def test_peerfacilityimport_validator_has_no_deterministic_job_id(
        self,
        get_facility_dataset_id,
        get_client_and_server_certs,
        NetworkClient,
        MorangoProfileController,
    ):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilityimport",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
            "username": "tester",
            "password": "mypassword",
        }
        network_client = NetworkClient.build_for_address.return_value
        network_client.base_url = "https://some.server.test/"
        controller = MorangoProfileController.return_value
        controller.create_network_connection.return_value = Mock()
        get_facility_dataset_id.return_value = (facility_id, 456)
        get_client_and_server_certs.return_value = None

        validator = PeerFacilityImportJobValidator(data=data)
        validator.is_valid(raise_exception=True)
        self.assertNotIn("job_id", validator.validated_data)

    def test_validate_peer_sync_job__device_no_baseurl(self):
        facility_id = self.facility.id
        self.device.base_url = ""
        self.device.save()
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "username": "tester",
            "password": "mypassword",
        }
        with self.assertRaises(serializers.ValidationError):
            PeerFacilitySyncJobValidator(data=data).is_valid(raise_exception=True)

    def test_validate_peer_sync_job__bad_url(self):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "/com.bad.url.www//:sptth",
            "username": "tester",
            "password": "mypassword",
        }
        with self.assertRaises(serializers.ValidationError):
            PeerFacilitySyncJobValidator(data=data).is_valid(raise_exception=True)

    @patch("kolibri.core.auth.tasks.NetworkClient")
    def test_validate_peer_sync_job__cannot_connect(self, NetworkClient):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://www.notfound.never",
            "username": "tester",
            "password": "mypassword",
        }
        NetworkClient.build_for_address.side_effect = NetworkLocationNotFound()
        with self.assertRaises(ResourceGoneError):
            PeerFacilitySyncJobValidator(data=data).is_valid(raise_exception=True)

    @patch("kolibri.core.auth.utils.sync.MorangoProfileController")
    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.utils.sync.get_facility_dataset_id")
    def test_validate_and_create_sync_credentials__unknown_facility(
        self, get_facility_dataset_id, NetworkClient, MorangoProfileController
    ):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
            "username": "tester",
            "password": "mypassword",
        }
        client = NetworkClient.return_value
        client.base_url = "https://some.server.test/"

        network_connection = Mock()
        controller = MorangoProfileController.return_value
        controller.create_network_connection.return_value = network_connection

        get_facility_dataset_id.side_effect = FacilityLookupError()
        with self.assertRaises(AuthenticationFailed):
            PeerFacilityImportJobValidator(data=data).is_valid(raise_exception=True)

    def test_validate_and_create_sync_credentials__not_authenticated(
        self,
    ):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
        }

        with self.assertRaises(serializers.ValidationError):
            PeerFacilityImportJobValidator(data=data).is_valid(raise_exception=True)

    @patch("kolibri.core.auth.utils.sync.MorangoProfileController")
    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.utils.sync.get_client_and_server_certs")
    @patch("kolibri.core.auth.utils.sync.get_facility_dataset_id")
    def test_validate_and_create_sync_credentials__authentication_failed(
        self,
        get_facility_dataset_id,
        get_client_and_server_certs,
        NetworkClient,
        MorangoProfileController,
    ):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
            "username": "tester",
            "password": "mypassword",
        }

        client = NetworkClient.return_value
        client.base_url = "https://some.server.test/"

        network_connection = Mock()
        controller = MorangoProfileController.return_value
        controller.create_network_connection.return_value = network_connection

        get_facility_dataset_id.return_value = (facility_id, 456)
        get_client_and_server_certs.side_effect = SyncError()

        with self.assertRaises(AuthenticationFailed):
            PeerFacilityImportJobValidator(data=data).is_valid(raise_exception=True)

    @patch("kolibri.core.auth.utils.sync.MorangoProfileController")
    @patch("kolibri.core.auth.tasks.NetworkClient")
    @patch("kolibri.core.auth.utils.sync.get_client_and_server_certs")
    @patch("kolibri.core.auth.utils.sync.get_facility_dataset_id")
    def test_validate_and_create_sync_credentials_no_credentials(
        self,
        get_facility_dataset_id,
        get_client_and_server_certs,
        NetworkClient,
        MorangoProfileController,
    ):
        facility_id = self.facility.id
        data = {
            "type": "kolibri.core.auth.tasks.peerfacilitysync",
            "facility": facility_id,
            "device_id": self.device.id,
            "baseurl": "https://some.server.test/extra/stuff",
        }

        client = NetworkClient.return_value
        client.base_url = "https://some.server.test/"

        network_connection = Mock()
        controller = MorangoProfileController.return_value
        controller.create_network_connection.return_value = network_connection

        get_facility_dataset_id.return_value = (facility_id, 456)
        get_client_and_server_certs.side_effect = MissingSyncCredentialsError()

        with self.assertRaises(PermissionDenied):
            PeerFacilitySyncJobValidator(data=data).is_valid(raise_exception=True)


class SoudTasksTestCase(TestCase):
    @patch("kolibri.core.auth.tasks.job_storage")
    @patch("kolibri.core.auth.tasks.soud_sync_processing")
    @patch("kolibri.core.auth.tasks.soud")
    def test_enqueue_soud_sync_processing__future__scheduled(
        self, mock_soud, mock_task, mock_job_storage
    ):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=30)
        mock_job = mock_job_storage.get_orm_job.return_value
        mock_job.state = State.QUEUED
        mock_job.scheduled_time = timezone.now()
        enqueue_soud_sync_processing()
        mock_task.enqueue_in.assert_not_called()

    @patch("kolibri.core.auth.tasks.job_storage")
    @patch("kolibri.core.auth.tasks.soud_sync_processing")
    @patch("kolibri.core.auth.tasks.soud")
    def test_enqueue_soud_sync_processing__future__running(
        self, mock_soud, mock_task, mock_job_storage
    ):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=1)
        mock_job = mock_job_storage.get_orm_job.return_value
        mock_job.state = State.RUNNING
        mock_job.scheduled_time = timezone.now()
        enqueue_soud_sync_processing()
        mock_task.enqueue_in.assert_not_called()

    @patch("kolibri.core.auth.tasks.job_storage")
    @patch("kolibri.core.auth.tasks.soud_sync_processing")
    @patch("kolibri.core.auth.tasks.soud")
    def test_enqueue_soud_sync_processing__future__reschedule(
        self, mock_soud, mock_task, mock_job_storage
    ):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=10)
        mock_job = mock_job_storage.get_orm_job.return_value
        mock_job.state = State.QUEUED
        mock_job.scheduled_time = timezone.now() + datetime.timedelta(seconds=15)
        enqueue_soud_sync_processing()
        mock_task.enqueue_in.assert_called_once_with(datetime.timedelta(seconds=10))

    @patch("kolibri.core.auth.tasks.job_storage")
    @patch("kolibri.core.auth.tasks.soud_sync_processing")
    @patch("kolibri.core.auth.tasks.soud")
    def test_enqueue_soud_sync_processing__completed__enqueue(
        self, mock_soud, mock_task, mock_job_storage
    ):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=10)
        mock_job = mock_job_storage.get_orm_job.return_value
        mock_job.state = State.COMPLETED
        # far in the past
        mock_job.scheduled_time = timezone.now() - datetime.timedelta(seconds=100)
        enqueue_soud_sync_processing()
        mock_task.enqueue_in.assert_called_once_with(datetime.timedelta(seconds=10))

    @patch("kolibri.core.auth.tasks.job_storage")
    @patch("kolibri.core.auth.tasks.soud_sync_processing")
    @patch("kolibri.core.auth.tasks.soud")
    def test_enqueue_soud_sync_processing__race__already_running(
        self, mock_soud, mock_task, mock_job_storage
    ):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=10)
        mock_job = mock_job_storage.get_orm_job.return_value
        mock_job.state = State.COMPLETED
        # far in the past
        mock_job.scheduled_time = timezone.now() - datetime.timedelta(seconds=100)
        mock_task.enqueue_in.side_effect = JobRunning()
        enqueue_soud_sync_processing()
        mock_task.enqueue_in.assert_called_once_with(datetime.timedelta(seconds=10))

    @patch("kolibri.core.auth.tasks.get_current_job")
    @patch("kolibri.core.auth.tasks.soud")
    def test_soud_sync_processing__requeue__now(self, mock_soud, mock_get_job):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(seconds=0)
        soud_sync_processing()
        mock_soud.execute_syncs.assert_called_once()
        mock_job = mock_get_job.return_value
        mock_job.retry_in.assert_called_once_with(datetime.timedelta(seconds=0))

    @patch("kolibri.core.auth.tasks.get_current_job")
    @patch("kolibri.core.auth.tasks.soud")
    def test_soud_sync_processing__requeue__future(self, mock_soud, mock_get_job):
        mock_soud.get_time_to_next_attempt.return_value = datetime.timedelta(
            seconds=100
        )
        soud_sync_processing()
        mock_soud.execute_syncs.assert_called_once()
        mock_job = mock_get_job.return_value
        mock_job.retry_in.assert_called_once_with(datetime.timedelta(seconds=100))

    @patch("kolibri.core.auth.tasks.get_current_job")
    @patch("kolibri.core.auth.tasks.soud")
    def test_soud_sync_processing__no_requeue(self, mock_soud, mock_get_job):
        mock_soud.get_time_to_next_attempt.return_value = None
        soud_sync_processing()
        mock_soud.execute_syncs.assert_called_once()
        mock_get_job.assert_not_called()
        mock_job = mock_get_job.return_value
        mock_job.retry_in.assert_not_called()


class CleanUpSyncsTaskValidatorTestCase(TestCase):
    def setUp(self):
        self.kwargs = {
            "type": cleanupsync.__name__,
            "push": True,
            "pull": False,
            "sync_filter": uuid4().hex,
            "client_instance_id": uuid4().hex,
        }

    def test_validator__no_push_no_pull(self):
        self.kwargs.pop("push")
        self.kwargs.pop("pull")
        validator = CleanUpSyncsValidator(data=self.kwargs)
        with self.assertRaisesRegex(serializers.ValidationError, "Either pull or push"):
            validator.is_valid(raise_exception=True)

    def test_validator__both_push_and_pull(self):
        self.kwargs.update(pull=True)
        validator = CleanUpSyncsValidator(data=self.kwargs)
        with self.assertRaisesRegex(
            serializers.ValidationError, "Only one of pull or push"
        ):
            validator.is_valid(raise_exception=True)

    def test_validator__no_client_instance_id_no_server_instance_id(self):
        self.kwargs.pop("client_instance_id")
        validator = CleanUpSyncsValidator(data=self.kwargs)
        with self.assertRaisesRegex(
            serializers.ValidationError,
            "Either client_instance_id or server_instance_id",
        ):
            validator.is_valid(raise_exception=True)

    def test_validator__both_client_instance_id_and_server_instance_id(self):
        self.kwargs.update(server_instance_id=uuid4().hex)
        validator = CleanUpSyncsValidator(data=self.kwargs)
        with self.assertRaisesRegex(
            serializers.ValidationError,
            "Only one of client_instance_id or server_instance_id",
        ):
            validator.is_valid(raise_exception=True)

    def test_validator__no_sync_filter(self):
        self.kwargs.pop("sync_filter")
        validator = CleanUpSyncsValidator(data=self.kwargs)
        with self.assertRaises(serializers.ValidationError):
            validator.is_valid(raise_exception=True)


class CleanUpSyncsTaskTestCase(TestCase):
    def setUp(self):
        self.kwargs = {
            "push": True,
            "pull": False,
            "sync_filter": uuid4().hex,
            "client_instance_id": uuid4().hex,
        }

    @patch("kolibri.core.auth.tasks.CleanUpSyncsValidator")
    def test_runs_validator(self, mock_validator):
        mock_validator.return_value = mock_validator
        mock_validator.is_valid.side_effect = serializers.ValidationError
        with self.assertRaises(serializers.ValidationError):
            cleanupsync(**self.kwargs)
        mock_validator.assert_called_with(
            data=dict(type=cleanupsync.__name__, **self.kwargs)
        )
        mock_validator.is_valid.assert_called_with(raise_exception=True)

    def test_actual_run__not_provisioned(self):
        clear_process_cache()
        with self.assertRaisesRegex(
            DeviceNotProvisionedError, "Kolibri is unprovisioned"
        ):
            cleanupsync(**self.kwargs)

    def _create_sync(self, last_activity_timestamp=None, client_instance_id=None):
        if last_activity_timestamp is None:
            last_activity_timestamp = timezone.now() - datetime.timedelta(hours=2)

        sync_session = SyncSession.objects.create(
            id=uuid4().hex,
            active=True,
            client_instance_id=client_instance_id or self.kwargs["client_instance_id"],
            server_instance_id=uuid4().hex,
            last_activity_timestamp=last_activity_timestamp,
            profile=PROFILE_FACILITY_DATA,
        )
        transfer_session = TransferSession.objects.create(
            id=uuid4().hex,
            active=True,
            sync_session=sync_session,
            push=self.kwargs["push"],
            filter=self.kwargs["sync_filter"],
            last_activity_timestamp=last_activity_timestamp,
        )
        return (sync_session, transfer_session)

    def test_actual_run__cleanup(self):
        provision_device()

        sync_session, transfer_session = self._create_sync()
        (
            alt_instance_id_sync_session,
            alt_instance_id_transfer_session,
        ) = self._create_sync(client_instance_id=uuid4().hex)
        recent_sync_session, recent_transfer_session = self._create_sync(
            last_activity_timestamp=timezone.now() - datetime.timedelta(minutes=1)
        )

        cleanupsync(**self.kwargs)

        sync_session.refresh_from_db()
        transfer_session.refresh_from_db()
        alt_instance_id_sync_session.refresh_from_db()
        alt_instance_id_transfer_session.refresh_from_db()

        self.assertFalse(sync_session.active)
        self.assertFalse(transfer_session.active)
        self.assertTrue(alt_instance_id_sync_session.active)
        self.assertTrue(alt_instance_id_transfer_session.active)
        self.assertTrue(recent_sync_session.active)
        self.assertTrue(recent_transfer_session.active)


class CleanupExpiredDeletedUsersTaskTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = Facility.objects.create(name="facility")

    @patch("kolibri.core.auth.tasks.get_current_job")
    def test_no_soft_deleted_users_does_not_reenqueue(self, mock_get_current_job):
        FacilityUser.soft_deleted_objects.all().delete()
        mock_job = Mock()
        mock_get_current_job.return_value = mock_job
        cleanup_expired_deleted_users()
        mock_job.retry_in.assert_not_called()

    @patch("kolibri.core.auth.tasks.get_current_job")
    def test_soft_deleted_users_does_reenqueue(self, mock_get_current_job):
        user = FacilityUser.objects.create(  # noqa: F841
            username="softdeleted", facility=self.facility, date_deleted=timezone.now()
        )
        mock_job = Mock()
        mock_get_current_job.return_value = mock_job
        cleanup_expired_deleted_users()
        mock_job.retry_in.assert_called_once_with(datetime.timedelta(days=1))

    @patch("kolibri.core.auth.tasks.get_current_job")
    def test_soft_deleted_users_future_deletion_date_does_reenqueue(
        self, mock_get_current_job
    ):
        future_date = timezone.now() + datetime.timedelta(days=10)
        user = FacilityUser.objects.create(  # noqa: F841
            username="future_softdeleted",
            facility=self.facility,
            date_deleted=future_date,
        )
        mock_job = Mock()
        mock_get_current_job.return_value = mock_job
        cleanup_expired_deleted_users()
        mock_job.retry_in.assert_called_once_with(datetime.timedelta(days=1))

    @patch("kolibri.core.auth.tasks.get_current_job")
    def test_expired_soft_deleted_user_gets_deleted_and_no_reenqueue(
        self, mock_get_current_job
    ):
        expired_date = timezone.now() - datetime.timedelta(days=31)
        user = FacilityUser.objects.create(
            username="expired_softdeleted",
            facility=self.facility,
            date_deleted=expired_date,
        )
        mock_job = Mock()
        mock_get_current_job.return_value = mock_job
        cleanup_expired_deleted_users()
        self.assertFalse(FacilityUser.all_objects.filter(id=user.id).exists())
        mock_job.retry_in.assert_not_called()


class KDPSyncDedupAPITestCase(APITestCase):
    # Exercises the real job storage (no class-level mock) so a manual KDP sync
    # can be observed deduplicating onto the scheduled recurring job.
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = Facility.objects.create(name="facility")
        cls.superuser = create_superuser(cls.facility)

    def setUp(self):
        self.client.login(username=self.superuser.username, password=DUMMY_PASSWORD)

    def _post_manual_kdp_sync(self, facility):
        return self.client.post(
            reverse("kolibri:core:task-list"),
            {
                "facility": facility.id,
                "type": "kolibri.core.auth.tasks.dataportalsync",
            },
            format="json",
        )

    def _dataportalsync_jobs(self, facility):
        return [
            job
            for job in job_storage.get_all_jobs()
            if job.func == "kolibri.core.auth.tasks.dataportalsync"
            and job.kwargs.get("facility") == facility.id
        ]

    def test_manual_kdp_sync_dedups_onto_scheduled(self):
        facility = Facility.objects.create(name="dedup-fac")
        job_storage.clear(force=True)
        # Scheduled recurring KDP sync (as registration/upgrade sets up).
        enqueue_automatic_kdp_sync(facility)
        scheduled_id = kdp_sync_job_id(facility.id)
        orm_before = job_storage.get_orm_job(scheduled_id)
        self.assertIsNone(orm_before.repeat)  # recurring

        response = self._post_manual_kdp_sync(facility)
        self.assertEqual(response.status_code, 200)

        # Exactly one dataportalsync job for this facility, and it is the
        # scheduled one.
        dp_jobs = self._dataportalsync_jobs(facility)
        self.assertEqual(len(dp_jobs), 1)
        self.assertEqual(dp_jobs[0].job_id, scheduled_id)
        # Recurrence preserved by the sync validator, run brought forward.
        orm_after = job_storage.get_orm_job(scheduled_id)
        self.assertIsNone(orm_after.repeat)
        self.assertLessEqual(
            orm_after.scheduled_time,
            timezone.now() + datetime.timedelta(seconds=10),
        )

    def test_manual_kdp_sync_while_scheduled_running_returns_running_job(self):
        facility = Facility.objects.create(name="running-fac")
        job_storage.clear(force=True)
        # Scheduled recurring KDP sync, moved to RUNNING before the manual click.
        enqueue_automatic_kdp_sync(facility)
        scheduled_id = kdp_sync_job_id(facility.id)
        job_storage.mark_job_as_running(scheduled_id)

        response = self._post_manual_kdp_sync(facility)
        # The running job is returned instead of a second concurrent job.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], scheduled_id)
        self.assertEqual(response.data["status"], State.RUNNING)

        dp_jobs = self._dataportalsync_jobs(facility)
        self.assertEqual(len(dp_jobs), 1)


class DeleteFacilityTaskExecutionTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility_to_delete = Facility.objects.create(name="delete_me")
        Facility.objects.create(name="keep_me")

    def test_deletefacility_removes_the_facility(self):
        with self.assertLogs("kolibri", level="INFO") as logs:
            deletefacility(self.facility_to_delete.id)
        self.assertIn(
            f"Found facility {self.facility_to_delete.id} <{self.facility_to_delete.dataset_id}> for deletion",
            "\n".join(logs.output),
        )
        self.assertFalse(
            Facility.objects.filter(id=self.facility_to_delete.id).exists()
        )


class ImportUsersFromCSVTaskTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.facility = Facility.objects.create(name="facility")
        self.filepath = self._save_csv(
            "UUID,USERNAME,PASSWORD,FULL_NAME,USER_TYPE,IDENTIFIER,BIRTH_YEAR,GENDER,ENROLLED_IN,ASSIGNED_TO\n"
            ",learner1,password,Learner,LEARNER,,,,,\n"
        )

    def _save_csv(self, content):
        filepath = private_storage.save(f"temp/{uuid4().hex}.csv", ContentFile(content))
        self.addCleanup(
            lambda: (
                private_storage.exists(filepath) and private_storage.delete(filepath)
            )
        )
        return filepath

    def test_deletes_file_on_import_error(self):
        self.filepath = self._save_csv("not,a,header\n")
        with self.assertRaises(BulkUserImportError):
            importusersfromcsv(self.filepath, facility=self.facility.id)
        self.assertFalse(private_storage.exists(self.filepath))

    def test_deletes_file_when_no_facility_exists(self):
        self.facility.delete()
        with self.assertRaises(BulkUserImportError):
            importusersfromcsv(self.filepath)
        self.assertFalse(private_storage.exists(self.filepath))

    def test_imports_users_and_deletes_file_on_wetrun(self):
        importusersfromcsv(self.filepath, facility=self.facility.id)
        self.assertTrue(
            FacilityUser.objects.filter(
                username="learner1", facility=self.facility
            ).exists()
        )
        self.assertFalse(private_storage.exists(self.filepath))

    def test_keeps_file_on_dryrun(self):
        importusersfromcsv(self.filepath, facility=self.facility.id, dryrun=True)
        self.assertFalse(FacilityUser.objects.filter(username="learner1").exists())
        self.assertTrue(private_storage.exists(self.filepath))


class ExportUsersToCSVTaskTestCase(TestCase):
    def test_writes_csv_to_storage(self):
        facility = Facility.objects.create(name="facility")
        FacilityUser.objects.create(username="learner1", facility=facility)
        filename = USER_CSV_EXPORT_FILENAMES["user"].format(
            facility.name, facility.id[:4]
        )
        self.addCleanup(private_storage.delete, filename)

        exportuserstocsv(facility=facility.id)

        with private_storage.open(filename) as f:
            self.assertIn(b"learner1", f.read())


class PeerUserImportTaskTestCase(TestCase):
    @patch(
        "kolibri.core.auth.utils.sync.NetworkClient.discover_from_address",
        side_effect=NetworkLocationNotFound(),
    )
    def test_unreachable_peer_raises_network_client_error(self, mock_discover):
        user_id = uuid4().hex
        for command, kwargs in (
            ("sync", {"facility": uuid4().hex}),
            ("resumesync", {"id": uuid4().hex}),
        ):
            with self.subTest(command=command):
                with self.assertRaisesMessage(
                    NetworkClientError, "Unable to connect to: http://example.com/"
                ):
                    peeruserimport(
                        command,
                        baseurl="http://example.com/",
                        user=user_id,
                        noninteractive=True,
                        **kwargs,
                    )
