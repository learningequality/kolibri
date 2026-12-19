import json
import zlib
from datetime import timedelta
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.test import TransactionTestCase
from requests.models import Response

from kolibri.core.analytics.models import PingbackStatus
from kolibri.core.analytics.tasks import _ping
from kolibri.core.analytics.tasks import DEFAULT_PING_CHECKRATE
from kolibri.core.analytics.tasks import DEFAULT_PING_INTERVAL
from kolibri.core.analytics.tasks import DEFAULT_PING_JOB_ID
from kolibri.core.analytics.tasks import DEFAULT_SERVER_URL
from kolibri.core.analytics.tasks import PingAtStartup
from kolibri.core.analytics.utils import ping_once
from kolibri.core.tasks.exceptions import JobNotFound
from kolibri.core.tasks.main import job_storage
from kolibri.utils import conf
from kolibri.utils.time_utils import local_now

from .test_utils import BaseDeviceSetupMixin


def load_zipped_json(data):
    try:
        data = zlib.decompress(data)
    except Exception:
        pass
    return json.loads(data)


def mocked_network_client_post_wrapper(json_data, status_code):
    def mocked_network_client_post(*args, **kwargs):
        class MockResponse(Response):
            def __init__(self):
                self.json_data = json_data
                self.status_code = status_code
                self._content = json.dumps(json_data).encode()
                self.reason = ""
                self.url = args[0]
                if 400 <= self.status_code < 600:
                    self.raise_for_status()

            def json(self):
                return self.json_data

        return MockResponse()

    return mocked_network_client_post


def mocked_pingback_ok_statistics_error(*args, **kwargs):
    if args[0].endswith("/statistics"):
        return mocked_network_client_post_wrapper({}, 500)(*args, **kwargs)
    return mocked_network_client_post_wrapper({"id": 17}, 200)(*args, **kwargs)


DEFAULT_PING_INTERVAL_SECONDS = 24 * 60 * 60


class PingTaskTestCase(TestCase):
    def test_ping_at_startup_apply_stamps_started(self):
        fake_now_str = "2026-01-01T00:00:00+00:00"
        task = mock.MagicMock()
        schedule = PingAtStartup(
            timedelta(0),
            interval=DEFAULT_PING_INTERVAL_SECONDS,
            repeat=None,
            retry_interval=DEFAULT_PING_CHECKRATE * 60,
        )
        with mock.patch("kolibri.core.analytics.tasks.local_now") as mock_local_now:
            mock_local_now.return_value.isoformat.return_value = fake_now_str
            schedule.apply(task)
        task.enqueue_in.assert_called_once()
        _, call_kwargs = task.enqueue_in.call_args
        assert call_kwargs["kwargs"]["started"] == fake_now_str

    @mock.patch("kolibri.core.analytics.tasks.ping_once")
    @mock.patch("kolibri.core.analytics.tasks.get_current_job")
    def test_ping_disabled_stops_repeating(self, mock_get_job, mock_ping_once):
        with mock.patch.dict(conf.OPTIONS["Deployment"], {"DISABLE_PING": True}):
            _ping("t", DEFAULT_SERVER_URL, DEFAULT_PING_CHECKRATE)
        mock_get_job.return_value.stop_repeating.assert_called_once()
        mock_ping_once.assert_not_called()

    @mock.patch("kolibri.core.analytics.tasks.ping_once")
    @mock.patch("kolibri.core.analytics.tasks.get_current_job")
    def test_ping_enabled_calls_ping_once(self, mock_get_job, mock_ping_once):
        with mock.patch.dict(conf.OPTIONS["Deployment"], {"DISABLE_PING": False}):
            _ping("t", DEFAULT_SERVER_URL, DEFAULT_PING_CHECKRATE)
        mock_get_job.return_value.stop_repeating.assert_not_called()
        mock_ping_once.assert_called_once()


class PingCommandTestCase(BaseDeviceSetupMixin, TestCase):
    @mock.patch(
        "kolibri.core.discovery.utils.network.client.NetworkClient.post",
        side_effect=mocked_network_client_post_wrapper({"id": 17}, 200),
    )
    def test_ping_succeeds(self, post_mock):
        before = local_now()
        call_command("ping", once=True)
        after = local_now()
        assert len(post_mock.call_args_list) == 2
        assert post_mock.call_args_list[0][0][0].endswith("/pingback")
        assert post_mock.call_args_list[1][0][0].endswith("/statistics")
        assert load_zipped_json(post_mock.call_args_list[1][1]["data"])["pi"] == 17
        assert before <= PingbackStatus.objects.get().last_succeeded <= after

    @mock.patch(
        "kolibri.core.discovery.utils.network.client.NetworkClient.post",
        side_effect=mocked_network_client_post_wrapper({"id": 17}, 200),
    )
    def test_ping_overwrites_earlier_success(self, post_mock):
        PingbackStatus.objects.create(last_succeeded=local_now() - timedelta(days=2))
        before = local_now()
        ping_once((local_now() - timedelta(days=3)).isoformat())
        after = local_now()
        assert before <= PingbackStatus.objects.get().last_succeeded <= after

    @mock.patch(
        "kolibri.core.discovery.utils.network.client.NetworkClient.post",
        side_effect=mocked_network_client_post_wrapper({}, 400),
    )
    def test_ping_fails(self, post_mock):
        earlier = local_now() - timedelta(days=2)
        PingbackStatus.objects.create(last_succeeded=earlier)
        with self.assertRaises(CommandError):
            call_command("ping", once=True)
        assert len(post_mock.call_args_list) == 1
        assert post_mock.call_args_list[0][0][0].endswith("/pingback")
        assert PingbackStatus.objects.get().last_succeeded == earlier

    @mock.patch(
        "kolibri.core.discovery.utils.network.client.NetworkClient.post",
        side_effect=mocked_pingback_ok_statistics_error,
    )
    def test_statistics_failure_still_records_last_succeeded(self, post_mock):
        before = local_now()
        with self.assertRaises(CommandError):
            call_command("ping", once=True)
        after = local_now()
        assert before <= PingbackStatus.objects.get().last_succeeded <= after


class PingScheduleCommandTestCase(TransactionTestCase):
    databases = "__all__"

    def setUp(self):
        job_storage.clear(force=True)

    def _assert_scheduled(self, interval, retry_interval):
        orm_job = job_storage.get_orm_job(DEFAULT_PING_JOB_ID)
        self.assertEqual(orm_job.interval, interval)
        self.assertEqual(orm_job.retry_interval, retry_interval)

    def test_schedule_uses_default_rates(self):
        call_command("ping")
        self._assert_scheduled(DEFAULT_PING_INTERVAL * 60, DEFAULT_PING_CHECKRATE * 60)

    def test_schedule_uses_given_rates(self):
        call_command("ping", "--interval", "5", "--checkrate", "0.5")
        self._assert_scheduled(300, 30)

    def test_non_numeric_rate_is_rejected(self):
        for option in ("--interval", "--checkrate"):
            with self.subTest(option=option):
                with self.assertRaisesRegex(CommandError, f"argument {option}: .*abc"):
                    call_command("ping", option, "abc")
        with self.assertRaises(JobNotFound):
            job_storage.get_orm_job(DEFAULT_PING_JOB_ID)
