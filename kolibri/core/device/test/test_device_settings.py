from unittest import mock
from unittest.mock import patch

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.test import TestCase

import kolibri.core.device.models as device_models
from kolibri.core.device.kolibri_plugin import CacheGenerationPlugin
from kolibri.core.device.models import ContentCacheKey
from kolibri.core.device.models import DeviceSettings
from kolibri.core.device.models import get_device_hostname
from kolibri.core.device.utils import get_device_setting
from kolibri.core.device.utils import LANDING_PAGE_SIGN_IN
from kolibri.core.utils.cache import process_cache as cache


class DeviceSettingsTestCase(TestCase):
    def setUp(self):
        cache.clear()

    def test_singleton(self):
        DeviceSettings.objects.create()
        with self.assertRaises(ValidationError):
            DeviceSettings.objects.create()

    def test_sharing_change_updates_content_cache_key(self):
        DeviceSettings.objects.create()
        previous_key = ContentCacheKey.get_cache_key()
        ds = DeviceSettings.objects.get()
        ds.allow_peer_unlisted_channel_import = True

        with self.captureOnCommitCallbacks(execute=True):
            ds.save()

        self.assertNotEqual(ContentCacheKey.get_cache_key(), previous_key)

    def test_unrelated_save_preserves_content_cache_key(self):
        ds = DeviceSettings.objects.create()
        previous_key = ContentCacheKey.get_cache_key()
        ds.name = "Renamed device"

        with self.captureOnCommitCallbacks(execute=True):
            ds.save()

        self.assertEqual(ContentCacheKey.get_cache_key(), previous_key)

    def test_invalid_sharing_change_preserves_content_cache_key(self):
        ds = DeviceSettings.objects.create()
        previous_key = ContentCacheKey.get_cache_key()
        ds.allow_peer_unlisted_channel_import = True
        ds.landing_page = "invalid"

        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(ValidationError):
                ds.save()

        self.assertEqual(ContentCacheKey.get_cache_key(), previous_key)
        self.assertFalse(
            DeviceSettings.objects.get().allow_peer_unlisted_channel_import
        )

    def test_get_setting(self):
        ds = DeviceSettings.objects.create()
        ds2 = DeviceSettings.objects.get()
        self.assertEqual(ds, ds2)

    def test_repeated_gets_served_from_in_process_memo(self):
        DeviceSettings.objects.create()
        with mock.patch.object(
            device_models, "cache", wraps=device_models.cache
        ) as cache_spy:
            DeviceSettings.objects.get()
            DeviceSettings.objects.get()
            DeviceSettings.objects.get()
        # First read populates the in-process memo; the rest are served from it
        # without touching the process_cache backend.
        self.assertEqual(cache_spy.get.call_count, 1)

    def test_memo_does_not_share_mutable_fields(self):
        DeviceSettings.objects.create()
        ds = DeviceSettings.objects.get()
        # Mutating a JSON field in place must not reach the memoized instance.
        ds.extra_settings["enable_automatic_download"] = "mutated"
        self.assertNotEqual(
            DeviceSettings.objects.get().extra_settings["enable_automatic_download"],
            "mutated",
        )

    def test_save_invalidates_in_process_memo(self):
        DeviceSettings.objects.create(language_id="en")
        # Populate the memo, then save through an instance fetched off the
        # memoized path, so the assertion can only pass if save() cleared it.
        DeviceSettings.objects.get()
        ds = DeviceSettings.objects.filter(pk=1).first()
        ds.language_id = "es"
        ds.save()
        self.assertEqual(DeviceSettings.objects.get().language_id, "es")

    def test_delete_invalidates_in_process_memo(self):
        DeviceSettings.objects.create()
        # Populate the memo before deleting.
        DeviceSettings.objects.get()
        DeviceSettings.objects.all().delete()
        with self.assertRaises(DeviceSettings.DoesNotExist):
            DeviceSettings.objects.get()

    def test_delete_setting(self):
        ds = DeviceSettings.objects.create()
        ds.delete()
        with self.assertRaises(DeviceSettings.DoesNotExist):
            DeviceSettings.objects.get()

    def test_delete_setting_queryset(self):
        DeviceSettings.objects.create()
        DeviceSettings.objects.all().delete()
        with self.assertRaises(DeviceSettings.DoesNotExist):
            DeviceSettings.objects.get()

    def test_delete_setting_manager(self):
        DeviceSettings.objects.create()
        DeviceSettings.objects.delete()
        with self.assertRaises(DeviceSettings.DoesNotExist):
            DeviceSettings.objects.get()

    def test_server_start_rotates_cache_generation(self):
        DeviceSettings.objects.create()
        previous = get_device_setting("cache_generation")

        CacheGenerationPlugin(mock.Mock()).START()

        self.assertNotEqual(get_device_setting("cache_generation"), previous)

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_server_run_rotates_cache_generation(self, mock_enqueue):
        DeviceSettings.objects.create()
        plugin = CacheGenerationPlugin(mock.Mock())
        plugin.START()
        started = get_device_setting("cache_generation")

        plugin.RUN()

        self.assertNotEqual(get_device_setting("cache_generation"), started)

    def test_server_start_before_provisioning_creates_no_device_settings(self):
        CacheGenerationPlugin(mock.Mock()).START()

        self.assertFalse(DeviceSettings.objects.exists())

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_server_run_warms_cached_views_in_the_new_generation(self, mock_enqueue):
        DeviceSettings.objects.create()
        plugin = CacheGenerationPlugin(mock.Mock())
        plugin.START()
        generations_at_enqueue = []
        mock_enqueue.side_effect = lambda: generations_at_enqueue.append(
            get_device_setting("cache_generation")
        )

        plugin.RUN()

        self.assertEqual(
            generations_at_enqueue, [get_device_setting("cache_generation")]
        )

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_language_change_warms_cached_views(self, mock_enqueue):
        ds = DeviceSettings.objects.create(language_id="en")

        with self.captureOnCommitCallbacks(execute=True):
            ds.language_id = "fr"
            ds.save()

        mock_enqueue.assert_called_once()

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_unchanged_language_does_not_warm_cached_views(self, mock_enqueue):
        ds = DeviceSettings.objects.create(language_id="en")

        with self.captureOnCommitCallbacks(execute=True):
            ds.language_id = "en"
            ds.save()

        mock_enqueue.assert_not_called()

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_language_cleared_does_not_warm_cached_views(self, mock_enqueue):
        ds = DeviceSettings.objects.create(language_id="en")

        with self.captureOnCommitCallbacks(execute=True):
            ds.language_id = None
            ds.save()

        mock_enqueue.assert_not_called()

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_initial_language_does_not_warm_cached_views(self, mock_enqueue):
        with self.captureOnCommitCallbacks(execute=True):
            DeviceSettings.objects.create(language_id=settings.LANGUAGE_CODE)

        mock_enqueue.assert_not_called()

    @patch("kolibri.core.device.tasks.warm_cached_views.enqueue_if_not")
    def test_language_set_from_unset_warms_cached_views(self, mock_enqueue):
        ds = DeviceSettings.objects.create(language_id=None)

        with self.captureOnCommitCallbacks(execute=True):
            ds.language_id = "fr"
            ds.save()

        # Unset means the settings language, so this is a genuine change - it is
        # reachable from the device settings page, not only at provisioning.
        mock_enqueue.assert_called_once()

    @pytest.mark.skip(
        reason="Other tests enabling the App plugin are not properly isolated"
    )
    def test_defaults(self, _):
        with self.assertRaises(DeviceSettings.DoesNotExist):
            DeviceSettings.objects.get()

        defaults = {
            # model fields
            "is_provisioned": False,
            "language_id": "en",
            "default_facility": None,
            "landing_page": LANDING_PAGE_SIGN_IN,
            "allow_guest_access": True,
            "allow_peer_unlisted_channel_import": False,
            "allow_learner_unassigned_resource_access": True,
            "name": get_device_hostname(),
            "allow_other_browsers_to_connect": False,
            "subset_of_users_device": False,
            # extra settings
            "allow_download_on_metered_connection": False,
            "enable_automatic_download": True,
            "allow_learner_download_resources": False,
            "set_limit_for_autodownload": False,
            "limit_for_autodownload": 0,
        }

        # TODO: the following fails when this test runs after test_api.py (assertion for clarity
        #       already tested in assertions below)
        ds = DeviceSettings()
        self.assertFalse(ds.allow_other_browsers_to_connect)

        for setting_key, setting_default in defaults.items():
            self.assertEqual(
                get_device_setting(setting_key),
                setting_default,
                f"Default value for setting '{setting_key}' is not '{setting_default}'",
            )
