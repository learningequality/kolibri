import errno
import os
import pathlib
import platform
import sys
import tempfile
import uuid
from collections import namedtuple
from datetime import timedelta
from unittest import mock
from unittest.mock import patch

import ifaddr
import pytest
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.urls import reverse
from django.utils import timezone
from morango.constants import transfer_statuses
from morango.models import DatabaseIDModel
from morango.models import InstanceIDModel
from morango.models import SyncSession
from morango.models import TransferSession
from parameterized import parameterized
from rest_framework import status
from rest_framework.test import APITestCase

import kolibri
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.models import validate_username
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import ClassroomFactory
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.test.test_api import FacilityUserFactory
from kolibri.core.content.models import ContentDownloadRequest
from kolibri.core.content.models import ContentRemovalRequest
from kolibri.core.content.models import ContentRequestReason
from kolibri.core.device.login_tokens import login_tokens
from kolibri.core.device.login_tokens import OSUserInfo
from kolibri.core.device.models import DevicePermissions
from kolibri.core.device.models import DeviceSettings
from kolibri.core.device.models import DeviceStatus
from kolibri.core.device.models import LearnerDeviceStatus
from kolibri.core.device.models import OSUser
from kolibri.core.device.models import StatusSentiment
from kolibri.core.device.models import SyncQueueStatus
from kolibri.core.device.models import UserSyncStatus
from kolibri.core.device.utils import app_initialize_url
from kolibri.core.discovery.models import LocalHostname
from kolibri.core.discovery.models import NetworkLocation
from kolibri.core.public.constants import user_sync_statuses
from kolibri.core.public.constants.user_sync_options import DELAYED_SYNC
from kolibri.utils import conf
from kolibri.utils import port_election
from kolibri.utils import server
from kolibri.utils.conf import OPTIONS
from kolibri.utils.tests.helpers import fake_nginx_on_port_80
from kolibri.utils.tests.helpers import fake_port_binds
from kolibri.utils.tests.helpers import override_option
from kolibri.utils.tests.helpers import pinned_http_port

DUMMY_PASSWORD = "password"


def _adapter(name, *ips, prefix=24):
    return ifaddr.Adapter(name, name, [ifaddr.IP(ip, prefix, name) for ip in ips])


class DeviceSettingsTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.settings = {
            "language_id": "en",
            "allow_guest_access": False,
            "allow_peer_unlisted_channel_import": True,
            "allow_learner_unassigned_resource_access": False,
        }

        cls.facility = FacilityFactory.create()
        provision_device(language_id="es", default_facility=cls.facility)
        cls.superuser = create_superuser(cls.facility)
        cls.user = FacilityUserFactory.create(facility=cls.facility)

    def setUp(self):
        super().setUp()
        clear_process_cache()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_requires_authentication(self):
        self.client.logout()
        response = self.client.post(
            reverse("kolibri:core:devicesettings"), self.settings, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_cannot_post(self):
        response = self.client.post(
            reverse("kolibri:core:devicesettings"), self.settings, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_cannot_put(self):
        response = self.client.put(
            reverse("kolibri:core:devicesettings"), self.settings, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_patch(self):
        device_settings = DeviceSettings.objects.get()
        self.assertEqual("es", device_settings.language_id)
        self.assertTrue(device_settings.allow_guest_access)
        self.assertFalse(device_settings.allow_peer_unlisted_channel_import)
        self.assertTrue(device_settings.allow_learner_unassigned_resource_access)

        self.client.patch(
            reverse("kolibri:core:devicesettings"), self.settings, format="json"
        )
        device_settings.refresh_from_db()

        self.assertEqual("en", device_settings.language_id)
        self.assertFalse(device_settings.allow_guest_access)
        self.assertTrue(device_settings.allow_peer_unlisted_channel_import)
        self.assertFalse(device_settings.allow_learner_unassigned_resource_access)

    def test_patch_allow_other_browsers_to_connect(self):
        device_settings = DeviceSettings.objects.get()
        self.assertTrue(device_settings.allow_other_browsers_to_connect)

        response = self.client.patch(
            reverse("kolibri:core:devicesettings"),
            {"allow_other_browsers_to_connect": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        device_settings.refresh_from_db()
        self.assertFalse(device_settings.allow_other_browsers_to_connect)

    def test_get_includes_allow_other_browsers_to_connect(self):
        response = self.client.get(
            reverse("kolibri:core:devicesettings"),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["allow_other_browsers_to_connect"])


class DevicePermissionsTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        clear_process_cache()
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        cls.user = FacilityUserFactory.create(facility=cls.facility)

    def setUp(self):
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_superuser_delete_own_permissions(self):
        response = self.client.delete(
            reverse(
                "kolibri:core:devicepermissions-detail",
                kwargs={"pk": self.superuser.devicepermissions.pk},
            ),
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_superuser_update_own_permissions(self):
        response = self.client.patch(
            reverse(
                "kolibri:core:devicepermissions-detail",
                kwargs={"pk": self.superuser.devicepermissions.pk},
            ),
            {"is_superuser": False},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_creating_duplicate_device_permissions(self):
        response = self.client.post(
            reverse("kolibri:core:devicepermissions-list"),
            {"user": self.superuser.pk, "is_superuser": False},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

        permissions = self.superuser.devicepermissions
        permissions.refresh_from_db()
        self.assertTrue(permissions.is_superuser)


@override_option("Deployment", "MINIMUM_DISK_SPACE", 0)
class FreeSpaceTestCase(APITestCase):
    databases = "__all__"

    def setUp(self):
        clear_process_cache()
        provision_device()
        self.facility = FacilityFactory.create()
        self.superuser = create_superuser(self.facility)
        self.user = FacilityUserFactory.create(facility=self.facility)
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_freespace(self):
        with mock.patch("kolibri.utils.system.shutil.disk_usage") as diskusage_mock:
            diskusage_result = namedtuple("diskusage_result", ["free"])
            diskusage_mock.return_value = diskusage_result(free=2)

            response = self.client.get(
                reverse("kolibri:core:freespace"), {"path": "Content"}
            )

            diskusage_mock.assert_called_with(OPTIONS["Paths"]["CONTENT_DIR"])
            self.assertEqual(response.data, {"freespace": 2})


class DeviceInfoTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        DatabaseIDModel.objects.create()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)

    def setUp(self):
        clear_process_cache()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_has_version(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(response.data["version"], kolibri.__version__)

    def test_urls(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertNotEqual(len(response.data["urls"]), 0)
        for url in response.data["urls"]:
            # Make sure each url is a valid link
            self.assertTrue(url.startswith("http://"))

    def _get_urls_with_adapters(self, adapters):
        with tempfile.TemporaryDirectory() as tmpdir:
            pid_file = os.path.join(tmpdir, "server.pid")
            with open(pid_file, "w", encoding="utf-8") as f:
                f.write(f"{os.getpid()}\n8080\n8081\n0\n")
            with patch("kolibri.utils.server.PID_FILE", pid_file), patch(
                "kolibri.utils.server.ifaddr.get_adapters", return_value=adapters
            ), patch(
                "kolibri.utils.server.get_outgoing_interface_address",
                return_value=None,
            ), override_option("Deployment", "LISTEN_ADDRESS", "0.0.0.0"):
                response = self.client.get(
                    reverse("kolibri:core:deviceinfo"), format="json"
                )
        return response.data["urls"]

    def test_no_localhost_urls_when_others_available(self):
        urls = self._get_urls_with_adapters(
            [
                _adapter("lo", "127.0.0.1", prefix=8),
                _adapter("eth0", "10.0.0.5"),
            ]
        )
        self.assertEqual(urls, ["http://10.0.0.5:8080/"])

    def test_localhost_urls_when_no_others_available(self):
        urls = self._get_urls_with_adapters([_adapter("lo", "127.0.0.1", prefix=8)])
        self.assertEqual(urls, ["http://127.0.0.1:8080/"])

    @patch("kolibri.utils.server.PID_FILE", "/nonexistent/server.pid")
    def test_no_urls_falls_back_to_request_url_with_prefix(self):
        with override_option("Deployment", "URL_PATH_PREFIX", "kolibri/"):
            response = self.client.get(
                reverse("kolibri:core:deviceinfo"), SERVER_NAME="10.0.0.2"
            )
        self.assertEqual(response.data["urls"], ["http://10.0.0.2/kolibri/"])

    def test_database_path(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        db_engine = settings.DATABASES["default"]["ENGINE"]
        db_path = response.data["database_path"]
        if db_engine.endswith("sqlite3"):
            self.assertEqual(db_path, settings.DATABASES["default"]["NAME"])
        elif db_engine.endswith("postgresql"):
            self.assertEqual(db_path, "postgresql")
        else:
            self.assertEqual(db_path, "unknown")

    def test_os(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(response.data["os"], platform.platform())

    def test_device_id(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(
            response.data["device_id"],
            InstanceIDModel.get_or_create_current_instance()[0].id,
        )

    def test_time_zone(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertTrue(response.data["server_timezone"], settings.TIME_ZONE)

    def test_free_space(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(type(response.data["content_storage_free_space"]), int)

    def test_superuser_permissions(self):
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(response.status_code, 200)

    def test_user_permissions(self):
        self.user = FacilityUserFactory.create(facility=self.facility)
        self.client.logout()
        self.client.login(
            username=self.user.username, password=DUMMY_PASSWORD, facility=self.facility
        )
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(response.status_code, 403)

    def test_user_with_permissions(self):
        self.user = FacilityUserFactory.create(facility=self.facility)
        DevicePermissions.objects.create(user=self.user, can_manage_content=True)
        self.client.logout()
        self.client.login(
            username=self.user.username, password=DUMMY_PASSWORD, facility=self.facility
        )
        response = self.client.get(reverse("kolibri:core:deviceinfo"), format="json")
        self.assertEqual(response.status_code, 200)


class ConnectionUrlsTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        DatabaseIDModel.objects.create()
        cls.facility = FacilityFactory.create()
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.superuser = create_superuser(cls.facility)

    def setUp(self):
        clear_process_cache()
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.pid_file = os.path.join(tmpdir.name, "server.pid")
        with open(self.pid_file, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n8080\n8081\n0\n")
        pid_file_patch = patch("kolibri.utils.server.PID_FILE", self.pid_file)
        pid_file_patch.start()
        self.addCleanup(pid_file_patch.stop)

    def _login(self, user):
        self.client.login(
            username=user.username, password=DUMMY_PASSWORD, facility=self.facility
        )

    def _get(self, **extra):
        return self.client.get(reverse("kolibri:core:connectionurls-list"), **extra)

    def _get_data(self, adapters, http_host="127.0.0.1:8080"):
        self._login(self.superuser)
        with patch(
            "kolibri.utils.server.ifaddr.get_adapters", return_value=adapters
        ), patch(
            "kolibri.utils.server.get_outgoing_interface_address", return_value=None
        ):
            return self._get(HTTP_HOST=http_host).data

    def _get_urls(self, adapters, **kwargs):
        return [entry["url"] for entry in self._get_data(adapters, **kwargs)]

    def test_superuser_allowed(self):
        self._login(self.superuser)
        self.assertEqual(self._get().status_code, 200)

    def test_facility_admin_allowed(self):
        admin = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_admin(admin)
        self._login(admin)
        self.assertEqual(self._get().status_code, 200)

    def test_facility_coach_allowed(self):
        coach = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_coach(coach)
        self._login(coach)
        self.assertEqual(self._get().status_code, 200)

    def test_class_coach_allowed(self):
        coach = FacilityUserFactory.create(facility=self.facility)
        self.classroom.add_coach(coach)
        self._login(coach)
        self.assertEqual(self._get().status_code, 200)

    def test_learner_denied(self):
        learner = FacilityUserFactory.create(facility=self.facility)
        self._login(learner)
        self.assertEqual(self._get().status_code, 403)

    def test_anonymous_denied(self):
        self.assertEqual(self._get().status_code, 403)

    def test_flags_local_hostnames_and_drops_loopback(self):
        LocalHostname.objects.create(hostname="kolibri.local")
        data = self._get_data(
            [
                _adapter("lo", "127.0.0.1", prefix=8),
                _adapter("eth0", "192.168.1.5"),
            ]
        )
        self.assertEqual(
            data,
            [
                {"url": "http://192.168.1.5:8080/", "is_local_hostname": False},
                {"url": "http://kolibri.local:8080/", "is_local_hostname": True},
            ],
        )

    def test_localhost_request_without_lan_address_returns_empty_list(self):
        urls = self._get_urls(
            [_adapter("lo", "127.0.0.1", prefix=8)], http_host="localhost:8080"
        )
        self.assertEqual(urls, [])

    def test_local_hostnames_without_lan_address_returns_empty_list(self):
        LocalHostname.objects.create(hostname="kolibri.local")
        LocalHostname.objects.create(hostname="lab.kolibri.local")
        urls = self._get_urls([_adapter("lo", "127.0.0.1", prefix=8)])
        self.assertEqual(urls, [])

    def test_loopback_listen_address_falls_back_to_network_request_url(self):
        self._login(self.superuser)
        with override_option("Deployment", "LISTEN_ADDRESS", "127.0.0.1"):
            response = self._get(HTTP_HOST="kolibri.school.example")
        self.assertEqual(
            response.data,
            [{"url": "http://kolibri.school.example/", "is_local_hostname": False}],
        )

    def test_drops_every_loopback_address(self):
        urls = self._get_urls(
            [
                _adapter("lo", "127.0.0.1", "127.0.1.1", prefix=8),
                _adapter("eth0", "192.168.1.5"),
            ]
        )
        self.assertEqual(urls, ["http://192.168.1.5:8080/"])

    def test_urls_include_url_path_prefix(self):
        LocalHostname.objects.create(hostname="kolibri.local")
        with override_option("Deployment", "URL_PATH_PREFIX", "kolibri/"):
            urls = self._get_urls([_adapter("eth0", "192.168.1.5")])
        self.assertEqual(
            urls,
            ["http://192.168.1.5:8080/kolibri/", "http://kolibri.local:8080/kolibri/"],
        )

    def test_ip_urls_ordered_with_container_and_vpn_networks_last(self):
        urls = self._get_urls(
            [
                _adapter("docker0", "172.17.0.1", prefix=16),
                _adapter("tun0", "10.8.0.2"),
                _adapter("eth0", "192.168.1.5"),
            ]
        )
        self.assertEqual(
            urls,
            [
                "http://192.168.1.5:8080/",
                "http://10.8.0.2:8080/",
                "http://172.17.0.1:8080/",
            ],
        )

    def test_no_urls_falls_back_to_request_url_with_prefix(self):
        os.remove(self.pid_file)
        self._login(self.superuser)
        with override_option("Deployment", "URL_PATH_PREFIX", "kolibri/"):
            response = self.client.get(
                reverse("kolibri:core:connectionurls-list"), SERVER_NAME="10.0.0.2"
            )
        self.assertEqual(
            response.data,
            [{"url": "http://10.0.0.2/kolibri/", "is_local_hostname": False}],
        )

    @patch("kolibri.utils.server.pid_exists", return_value=False)
    def test_stale_pid_file_falls_back_to_request_url(self, _mock_pid_exists):
        urls = self._get_urls([_adapter("eth0", "10.0.0.5")], http_host="10.0.0.2")
        self.assertEqual(urls, ["http://10.0.0.2/"])


class _HttpPortTestMixin:
    databases = "__all__"

    def setUp(self):
        clear_process_cache()
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.home = tmpdir.name
        self.pid_file = os.path.join(self.home, "server.pid")
        self._write_pid_file(os.getpid(), 8085)
        self.flag_file = os.path.join(self.home, "process_control.flag")
        self.proc = pathlib.Path(self.home) / "proc"
        self.monkeypatch = monkeypatch = pytest.MonkeyPatch()
        self.addCleanup(monkeypatch.undo)
        monkeypatch.delenv("KOLIBRI_HTTP_PORT", raising=False)
        monkeypatch.delenv("KOLIBRI_LISTEN_PORT", raising=False)
        monkeypatch.setattr(server, "PID_FILE", self.pid_file)
        monkeypatch.setattr(server, "PROCESS_CONTROL_FLAG", self.flag_file)
        monkeypatch.setattr(conf, "KOLIBRI_HOME", self.home)
        monkeypatch.setattr(sys, "argv", ["kolibri", "start"])
        self.probes = fake_port_binds(monkeypatch)
        monkeypatch.setattr(port_election, "PROCFS_PATH", str(self.proc))

    def _write_pid_file(self, pid, port):
        with open(self.pid_file, "w", encoding="utf-8") as f:
            f.write(f"{pid}\n{port}\n\n{server.STATUS_RUNNING}\n")

    def _get(self):
        return self.client.get(reverse("kolibri:core:httpport-list"))

    def _post(self, port):
        return self.client.post(
            reverse("kolibri:core:httpport-list"), {"port": port}, format="json"
        )

    def _pinned_port(self):
        return pinned_http_port(os.path.join(self.home, "options.ini"))

    def _flag(self):
        if not os.path.exists(self.flag_file):
            return None
        with open(self.flag_file, encoding="utf-8") as f:
            return f.read()


class HttpPortTestCase(_HttpPortTestMixin, APITestCase):
    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        cls.admin = FacilityUserFactory.create(facility=cls.facility)
        cls.facility.add_admin(cls.admin)

    def setUp(self):
        super().setUp()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def _enter(self, context):
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def test_get_reports_served_port(self):
        self.assertEqual(self._get().data, {"port": 8085, "readonly_reason": None})

    @parameterized.expand(
        [
            (
                "environment_variable",
                lambda t: t.monkeypatch.setenv("KOLIBRI_HTTP_PORT", "8085"),
                "ENVIRONMENT_VARIABLE",
            ),
            (
                "command_line_port",
                lambda t: t.monkeypatch.setattr(
                    sys, "argv", ["kolibri", "start", "--port", "8080"]
                ),
                "COMMAND_LINE",
            ),
            (
                "command_line_port_with_equals",
                lambda t: t.monkeypatch.setattr(
                    sys, "argv", ["kolibri", "start", "--port=8080"]
                ),
                "COMMAND_LINE",
            ),
            (
                "advertised_port",
                lambda t: t._enter(
                    override_option("Deployment", "ADVERTISED_HTTP_PORT", 80)
                ),
                "ADVERTISED_HTTP_PORT",
            ),
            (
                "no_restart_hooks",
                lambda t: t._enter(override_option("Deployment", "RESTART_HOOKS", [])),
                "CANNOT_RESTART",
            ),
            (
                "no_running_server",
                lambda t: os.remove(t.pid_file),
                "CANNOT_RESTART",
            ),
            (
                "another_process_serves",
                lambda t: t._write_pid_file(os.getppid(), 8085),
                "CANNOT_RESTART",
            ),
        ]
    )
    def test_get_reports_readonly_reason(self, _, arrange, reason):
        arrange(self)
        response = self._get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["readonly_reason"], reason)

    def test_post_free_port_pins_it_and_restarts(self):
        response = self._post(8081)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"port": 8081})
        self.assertEqual(self._pinned_port(), "8081")
        self.assertEqual(self._flag(), "restart")

    def test_post_served_port_pins_it(self):
        self.probes.errors[8085] = errno.EADDRINUSE
        self.assertEqual(self._post(8085).status_code, 200)
        self.assertEqual(self._pinned_port(), "8085")

    @pytest.mark.skipif(sys.platform == "win32", reason="fake procfs needs symlinks")
    def test_post_busy_port_names_occupant(self):
        self.probes.errors[80] = errno.EADDRINUSE
        fake_nginx_on_port_80(self.proc)
        response = self._post(80)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data[0]["id"], "PORT_IN_USE_BY_PROCESS")
        self.assertEqual(
            response.data[0]["metadata"]["message"], "nginx (nginx.service)"
        )
        self.assertIsNone(self._pinned_port())
        self.assertIsNone(self._flag())

    def test_post_while_readonly_is_forbidden(self):
        self.monkeypatch.setenv("KOLIBRI_HTTP_PORT", "8085")
        self.assertEqual(self._post(8081).status_code, 403)
        self.assertIsNone(self._pinned_port())
        self.assertIsNone(self._flag())

    def test_facility_admin_is_forbidden(self):
        self.client.logout()
        self.client.login(
            username=self.admin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self.assertEqual(self._get().status_code, 403)
        self.assertEqual(self._post(8081).status_code, 403)
        self.assertIsNone(self._pinned_port())


class UnprovisionedHttpPortTestCase(_HttpPortTestMixin, APITestCase):
    def test_anonymous_user_can_change_port(self):
        self.assertEqual(self._get().status_code, 200)
        self.assertEqual(self._post(8081).status_code, 200)
        self.assertEqual(self._pinned_port(), "8081")


class DeviceNameTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.device_name = {"name": "test device"}
        cls.facility = FacilityFactory.create()
        provision_device(language_id="es", default_facility=cls.facility)
        cls.superuser = create_superuser(cls.facility)
        cls.user = FacilityUserFactory.create(facility=cls.facility)

    def setUp(self):
        clear_process_cache()
        super().setUp()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_requires_authentication(self):
        self.client.logout()
        response = self.client.post(
            reverse("kolibri:core:devicename"), self.device_name, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_existing_device_name(self):
        response = self.client.get(reverse("kolibri:core:devicename"))
        self.assertEqual(
            response.data["name"],
            InstanceIDModel.get_or_create_current_instance()[0].hostname[:50],
        )

    def test_patch(self):
        device_settings = DeviceSettings.objects.get()
        self.assertEqual(
            device_settings.name,
            InstanceIDModel.get_or_create_current_instance()[0].hostname[:50],
        )

        response = self.client.patch(
            reverse("kolibri:core:devicename"), self.device_name, format="json"
        )
        self.assertEqual(response.data, self.device_name)
        device_settings.refresh_from_db()

        self.assertEqual(device_settings.name, self.device_name["name"])
        self.assertNotEqual(
            device_settings.name,
            InstanceIDModel.get_or_create_current_instance()[0].hostname[:50],
        )

    @mock.patch(
        "kolibri.core.device.viewsets.device_settings.update_zeroconf_broadcast"
    )
    def test_patch_triggers_zeroconf_update(self, mock_update_zeroconf):
        self.client.patch(
            reverse("kolibri:core:devicename"), self.device_name, format="json"
        )
        mock_update_zeroconf.assert_called_once_with()

    def test_device_name_max_length(self):
        name_before = DeviceSettings.objects.get().name
        response = self.client.patch(
            reverse("kolibri:core:devicename"),
            {"name": "a" * 60},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["id"], "MAX_LENGTH")
        self.assertEqual(response.data[0]["metadata"]["field"], "name")
        self.assertEqual(DeviceSettings.objects.get().name, name_before)

    def test_device_name_null(self):
        name_before = DeviceSettings.objects.get().name
        response = self.client.patch(
            reverse("kolibri:core:devicename"), {"name": None}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data[0]["metadata"]["field"], "name")
        self.assertEqual(DeviceSettings.objects.get().name, name_before)


class UserSyncStatusTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        cls.facility = FacilityFactory.create()
        cls.superuser = create_superuser(cls.facility)
        cls.user1 = FacilityUserFactory.create(facility=cls.facility)
        cls.user2 = FacilityUserFactory.create(facility=cls.facility)
        cls.classroom = ClassroomFactory.create(parent=cls.facility)
        cls.classroom.add_member(cls.user1)
        cls.classroom.add_coach(cls.superuser)
        syncdata = {
            "id": uuid.uuid4().hex,
            "start_timestamp": timezone.now(),
            "last_activity_timestamp": timezone.now(),
            "active": False,
            "is_server": False,
            "client_instance_id": None,
            "server_instance_id": None,
            "extra_fields": {},
        }
        cls.syncsession1 = SyncSession.objects.create(**syncdata)
        data1 = {
            "user_id": cls.user1.id,
            "sync_session": cls.syncsession1,
            "status": SyncQueueStatus.Queued,
        }
        cls.syncstatus1 = UserSyncStatus.objects.create(**data1)

        syncdata2 = {
            "id": uuid.uuid4().hex,
            "start_timestamp": timezone.now(),
            "last_activity_timestamp": timezone.now(),
            "active": False,
            "is_server": False,
            "client_instance_id": None,
            "server_instance_id": None,
            "extra_fields": {},
        }
        cls.syncsession2 = SyncSession.objects.create(**syncdata2)
        data2 = {
            "user_id": cls.user2.id,
            "sync_session": cls.syncsession2,
            "status": SyncQueueStatus.Pending,
        }
        cls.syncstatus2 = UserSyncStatus.objects.create(**data2)

    def _create_transfer_session(self, **data):
        defaults = {
            "id": uuid.uuid4(),
            "filter": "no-filter",
            "push": True,
            "active": True,
            "sync_session": self.syncsession1,
            "last_activity_timestamp": timezone.now(),
            "transfer_stage_status": transfer_statuses.COMPLETED,
        }
        defaults.update(data)
        TransferSession.objects.create(**defaults)

    def _create_device_status(self, *status):
        instance_id = uuid.uuid4()
        return LearnerDeviceStatus.objects.create(
            instance_id=instance_id,
            user=self.user1,
            **dict(zip(("status", "status_sentiment"), status)),
        )

    def setUp(self):
        clear_process_cache()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_usersyncstatus_detail_out_of_range_id_returns_404(self):
        response = self.client.get(
            reverse(
                "kolibri:core:usersyncstatus-detail",
                kwargs={"pk": "99999999999999999999"},
            )
        )
        self.assertEqual(response.status_code, 404)

    def test_usersyncstatus_list(self):
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        expected_count = UserSyncStatus.objects.count()
        self.assertEqual(len(response.data), expected_count)

    def test_user_sync_status_class_single_user_for_filter(self):
        response = self.client.get(
            reverse("kolibri:core:usersyncstatus-list"),
            data={"user": self.user1.id},
        )
        expected_count = UserSyncStatus.objects.filter(user_id=self.user1.id).count()
        self.assertEqual(len(response.data), expected_count)

    def test_user_sync_status_class_list_for_filter(self):
        response = self.client.get(
            reverse("kolibri:core:usersyncstatus-list"),
            data={"member_of": self.classroom.id},
        )
        self.assertEqual(len(response.data), 1)

    def test_usersyncstatus_list_learner_permissions(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)

    def test_usersyncstatus_list_facility_admin_permissions(self):
        fadmin = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_admin(fadmin)
        self.client.login(
            username=fadmin.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        expected_count = UserSyncStatus.objects.count()
        self.assertEqual(len(response.data), expected_count)

    def test_usersyncstatus_list_facility_coach_permissions(self):
        fcoach = FacilityUserFactory.create(facility=self.facility)
        self.facility.add_coach(fcoach)
        self.client.login(
            username=fcoach.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        expected_count = UserSyncStatus.objects.count()
        self.assertEqual(len(response.data), expected_count)

    def test_usersyncstatus_list_class_coach_permissions(self):
        ccoach = FacilityUserFactory.create(facility=self.facility)
        self.classroom.add_coach(ccoach)
        self.client.login(
            username=ccoach.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)

    def test_usersyncstatus_list_learner_error_state(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            transfer_stage_status=transfer_statuses.ERRORED,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.UNABLE_TO_SYNC)

    def test_usersyncstatus_list_learner_syncing_state(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            transfer_stage_status=transfer_statuses.STARTED,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.SYNCING)

    def test_usersyncstatus_list_learner_syncing_state_old_error(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            last_activity_timestamp=timezone.now() - timedelta(seconds=100),
            transfer_stage_status=transfer_statuses.ERRORED,
        )
        self._create_transfer_session(
            transfer_stage_status=transfer_statuses.STARTED,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.SYNCING)

    def test_usersyncstatus_list_learner_recent_success(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self.syncstatus1.status = SyncQueueStatus.Pending
        self.syncstatus1.save()
        self._create_transfer_session(
            active=False,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.RECENTLY_SYNCED)

    def test_usersyncstatus_list_learner_queued(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        last_sync = timezone.now() - timedelta(seconds=DELAYED_SYNC * 2)
        self.syncsession1.last_activity_timestamp = last_sync
        self.syncsession1.save()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.QUEUED)

    def test_usersyncstatus_list_learner_queued_recent_success(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

        self._create_transfer_session(
            active=False,
        )
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.RECENTLY_SYNCED)

    def test_usersyncstatus_list_learner_queued_not_recent_success(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

        last_sync = timezone.now() - timedelta(seconds=DELAYED_SYNC * 2)
        self.syncsession1.last_activity_timestamp = last_sync
        self.syncsession1.save()
        self._create_transfer_session(
            active=False,
            last_activity_timestamp=last_sync,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.QUEUED)

    def test_usersyncstatus_list_learner_not_recent_success(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self.syncstatus1.status = SyncQueueStatus.Pending
        self.syncstatus1.save()
        last_sync = timezone.now() - timedelta(seconds=DELAYED_SYNC * 2)
        self.syncsession1.last_activity_timestamp = last_sync
        self.syncsession1.save()
        self._create_transfer_session(
            active=False,
            last_activity_timestamp=last_sync,
        )

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(
            response.data[0]["status"], user_sync_statuses.NOT_RECENTLY_SYNCED
        )

    def test_usersyncstatus_list_learner_no_sync_session(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self.syncstatus1.status = SyncQueueStatus.Pending
        previous_sync_session = self.syncstatus1.sync_session
        self.syncstatus1.sync_session = None
        self.syncstatus1.save()

        try:
            response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
            self.assertEqual(len(response.data), 1)
            self.assertEqual(response.data[0]["user"], self.user1.id)
            self.assertEqual(
                response.data[0]["status"], user_sync_statuses.NOT_RECENTLY_SYNCED
            )
        finally:
            # Not doing this leads to weird unexpected test contagion.
            self.syncstatus1.sync_session = previous_sync_session
            self.syncstatus1.save()

    def test_usersyncstatus_list__insufficient_storage(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        device_status = self._create_device_status(*DeviceStatus.InsufficientStorage)
        self.syncsession1.client_instance_id = device_status.instance_id
        self.syncsession1.save()

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(
            response.data[0]["status"], user_sync_statuses.INSUFFICIENT_STORAGE
        )

    def test_usersyncstatus_list__unknown_negative_device_status(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        device_status = self._create_device_status("oopsie", StatusSentiment.Negative)
        self.syncsession1.client_instance_id = device_status.instance_id
        self.syncsession1.save()

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.UNABLE_TO_SYNC)

    def test_usersyncstatus_list__unknown_non_negative_device_status(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        device_status = self._create_device_status("oopsie", StatusSentiment.Neutral)
        self.syncsession1.client_instance_id = device_status.instance_id
        self.syncsession1.save()

        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.RECENTLY_SYNCED)

    def test_downloads_queryset(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        content_request = ContentDownloadRequest.build_for_user(self.user1)
        content_request.contentnode_id = uuid.uuid4().hex
        device_status = self._create_device_status("oopsie", StatusSentiment.Neutral)
        self.syncsession1.client_instance_id = device_status.instance_id
        self.syncsession1.save()
        content_request.save()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["user"], self.user1.id)
        self.assertEqual(response.data[0]["status"], user_sync_statuses.RECENTLY_SYNCED)
        self.assertTrue(response.data[0]["has_downloads"])
        self.assertIsNone(response.data[0]["last_download_removed"])

    def test_downloads_queryset__content_request_removed(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        content_request = ContentDownloadRequest.build_for_user(self.user1)
        content_request.contentnode_id = uuid.uuid4().hex
        content_request.save()
        content_removal_request = ContentRemovalRequest.build_for_user(self.user1)
        content_removal_request.contentnode_id = content_request.contentnode_id
        content_removal_request.save()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertFalse(response.data[0]["has_downloads"])

    def test_downloads_queryset__sync_downloads_in_progress(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        content_request = ContentDownloadRequest.build_for_user(self.user1)
        content_request.contentnode_id = uuid.uuid4().hex
        content_request.reason = ContentRequestReason.SyncInitiated
        content_request.save()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertTrue(response.data[0]["sync_downloads_in_progress"])

    def test_downloads_queryset__sync_downloads_in_progress_removed(self):
        self.client.login(
            username=self.user1.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )
        self._create_transfer_session(
            active=False,
        )
        content_request = ContentDownloadRequest.build_for_user(self.user1)
        content_request.contentnode_id = uuid.uuid4().hex
        content_request.reason = ContentRequestReason.SyncInitiated
        content_request.save()
        content_removal_request = ContentRemovalRequest.build_for_user(self.user1)
        content_removal_request.contentnode_id = content_request.contentnode_id
        content_removal_request.reason = ContentRequestReason.SyncInitiated
        content_removal_request.save()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertFalse(response.data[0]["sync_downloads_in_progress"])

    def test_usersyncstatus_list_subset_of_users_device_no_peers_returns_empty(self):
        NetworkLocation.objects.filter(subset_of_users_device=False).delete()
        device_settings = DeviceSettings.objects.get()
        device_settings.subset_of_users_device = True
        device_settings.save()
        clear_process_cache()
        response = self.client.get(reverse("kolibri:core:usersyncstatus-list"))
        self.assertEqual(list(response.data), [])


class InitializeEndpointTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device(default_facility=cls.facility)
        cls.superuser = create_superuser(cls.facility)

    def _log_in_os_user(self, os_user_id, account_name=None, full_name=""):
        auth_token = login_tokens.generate_for_user(
            OSUserInfo(os_user_id, account_name or os_user_id, full_name, False)
        )
        self.client.logout()
        self.client.get(app_initialize_url(auth_token=auth_token))
        user_id = self.client.session.load().get(SESSION_KEY)
        self.assertIsNotNone(user_id)
        return FacilityUser.objects.get(id=user_id)

    def test_os_user_capability_enabled_log_in(self):
        user = self._log_in_os_user("test_user")
        self.assertEqual(user.os_user.os_username, "test_user")
        self.assertNotEqual(self.superuser.id, user.id)

    def test_existing_os_user_signs_in_by_os_user_id(self):
        existing = FacilityUserFactory.create(facility=self.facility)
        OSUser.objects.create(os_username="jane", user=existing)
        user = self._log_in_os_user("jane", account_name="jane.doe")
        self.assertEqual(user.id, existing.id)

    def test_same_named_os_users_in_different_domains_get_different_users(self):
        corp_user = self._log_in_os_user("CORP\\alice", account_name="alice")
        desktop_user = self._log_in_os_user("DESKTOP\\alice", account_name="alice")
        self.assertEqual(corp_user.username, "alice")
        self.assertNotEqual(desktop_user.id, corp_user.id)

    def test_os_username_with_invalid_characters_gets_valid_username(self):
        for os_username in ("Jane Doe", "jane.doe-2", "a" * 40):
            with self.subTest(os_username=os_username):
                user = self._log_in_os_user(os_username)
                validate_username(user.username)

    def test_email_os_username_is_kept(self):
        user = self._log_in_os_user("jane@corp.example.com")
        self.assertEqual(user.username, "jane@corp.example.com")

    def test_os_user_full_name_is_set(self):
        user = self._log_in_os_user("jane", full_name="Jane Doe")
        self.assertEqual(user.full_name, "Jane Doe")

    def test_empty_os_user_full_name_falls_back_to_account_name(self):
        user = self._log_in_os_user("CORP\\jane", account_name="jane")
        self.assertEqual(user.full_name, "jane")

    def test_long_os_user_full_name_is_truncated(self):
        user = self._log_in_os_user("jane", full_name="J" * 150)
        self.assertEqual(user.full_name, "J" * 120)

    def test_no_os_user_capability_no_log_in(self):
        initialize_url = app_initialize_url()
        self.client.get(initialize_url)
        session_data = self.client.session.load()
        user_id = session_data.get(SESSION_KEY)
        self.assertIsNone(user_id)

    def test_os_user_without_name_no_log_in(self):
        auth_token = login_tokens.generate_for_user(OSUserInfo("", "", "", True))
        response = self.client.get(app_initialize_url(auth_token=auth_token))
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.client.session.load().get(SESSION_KEY))
        self.assertFalse(FacilityUser.objects.filter(username="").exists())

    def test_os_user_capability_enabled_already_logged_in_no_change(self):
        auth_token = login_tokens.generate_for_user(
            OSUserInfo("test_user", "test_user", "", False)
        )
        self.client.login(username=self.superuser.username, password="password")
        self.client.get(app_initialize_url(auth_token=auth_token))
        session_data = self.client.session.load()
        user_id = session_data.get(SESSION_KEY)
        user = FacilityUser.objects.get(id=user_id)
        self.assertFalse(hasattr(user, "os_user"))
        self.assertEqual(self.superuser.id, user.id)

    def test_redirect_relative_next_url(self):
        """A relative same-host path is accepted."""
        url = app_initialize_url(next_url="/learn/")
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/learn/")

    def test_redirect_absolute_same_host_next_url(self):
        """A fully-qualified URL pointing at the test host is accepted."""
        url = app_initialize_url(next_url="http://testserver/learn/")
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "http://testserver/learn/")

    def test_redirect_absolute_different_host_falls_back(self):
        """A fully-qualified URL pointing at a foreign host falls back to /."""
        url = app_initialize_url(next_url="http://evil.com/steal")
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_redirect_protocol_relative_falls_back(self):
        """A protocol-relative URL (//evil.com/foo) falls back to /."""
        url = app_initialize_url(next_url="//evil.com/foo")
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_redirect_absent_next_falls_back(self):
        """When ?next= is absent, the redirect target is /."""
        url = app_initialize_url()
        response = self.client.get(url, follow=False)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")

    def test_redirect_referer_ignored_with_invalid_next(self):
        """HTTP_REFERER is no longer used as a fallback."""
        url = app_initialize_url(next_url="http://evil.com/steal")
        response = self.client.get(
            url,
            follow=False,
            HTTP_REFERER="http://testserver/valid/",
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")


class PathPermissionViewTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        cls.facility = FacilityFactory.create()
        provision_device(language_id="en", default_facility=cls.facility)
        cls.superuser = create_superuser(cls.facility)

    def setUp(self):
        super().setUp()
        clear_process_cache()
        self.client.login(
            username=self.superuser.username,
            password=DUMMY_PASSWORD,
            facility=self.facility,
        )

    def test_requires_authentication(self):
        self.client.logout()
        response = self.client.get(
            reverse("kolibri:core:pathpermission"), {"path": "/tmp"}
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_returns_submitted_path_not_realpath(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            link = os.path.join(tmpdir, "link")
            target = os.path.join(tmpdir, "target")
            os.mkdir(target)
            os.symlink(target, link)
            response = self.client.get(
                reverse("kolibri:core:pathpermission"), {"path": link}
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            # The response must echo the submitted path, not the symlink target
            self.assertEqual(response.data["path"], link)
            self.assertNotEqual(response.data["path"], target)

    def test_tilde_path_not_expanded(self):
        # ~root/.ssh must NOT be expanded to /root/.ssh
        response = self.client.get(
            reverse("kolibri:core:pathpermission"), {"path": "~root/.ssh"}
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # The response path must be the literal submitted string
        self.assertEqual(response.data["path"], "~root/.ssh")
        # directory check must be False (literal path does not exist)
        self.assertFalse(response.data["directory"])

    def test_real_dir_writable_and_directory(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            response = self.client.get(
                reverse("kolibri:core:pathpermission"), {"path": tmpdir}
            )
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertTrue(response.data["directory"])
            self.assertTrue(response.data["writable"])
            self.assertEqual(response.data["path"], tmpdir)
