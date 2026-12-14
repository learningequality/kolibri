import sqlite3
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import override_settings
from django.test import TestCase
from morango.models import InstanceIDModel

from kolibri.core.device.middleware import SecretKeyMiddleware
from kolibri.utils.stored_settings import get_secret_key_for_instance
from kolibri.utils.tests.helpers import read_stored_secret_key
from kolibri.utils.tests.helpers import use_sqlite_database


class SecretKeyMiddlewareTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.kolibri_home = Path(temp_dir.name)

    def _request(self):
        with use_sqlite_database(self.kolibri_home / "db.sqlite3"):
            self.client.get("/")

    def _clone_database(self):
        with use_sqlite_database(self.kolibri_home / "db.sqlite3"):
            return get_secret_key_for_instance("instance-the-database-was-cloned-from")

    @override_settings(SECRET_KEY="configured-key")
    def test_secret_key_set_by_the_settings_module_is_kept(self):
        self._request()

        self.assertEqual(settings.SECRET_KEY, "configured-key")

    @override_settings(SECRET_KEY="")
    def test_unset_secret_key_is_loaded_from_the_database(self):
        self._request()

        self.assertEqual(settings.SECRET_KEY, read_stored_secret_key(self.kolibri_home))

    @override_settings(SECRET_KEY="")
    def test_loading_and_rotating_the_key_opens_one_database_connection(self):
        cloned_key = self._clone_database()

        with patch(
            "kolibri.utils.stored_settings.sqlite3.connect", wraps=sqlite3.connect
        ) as connect:
            self._request()

        self.assertNotEqual(settings.SECRET_KEY, cloned_key)
        self.assertEqual(connect.call_count, 1)

    @override_settings(SECRET_KEY="")
    def test_concurrent_request_during_rotation_does_not_see_the_cloned_key(self):
        cloned_key = self._clone_database()
        rotating = threading.Event()
        second_request_done = threading.Event()
        seen_keys = []
        middleware = SecretKeyMiddleware(
            lambda request: seen_keys.append(settings.SECRET_KEY)
        )

        def current_instance_during_second_request():
            rotating.set()
            second_request_done.wait(timeout=1)
            return SimpleNamespace(id="current-instance"), False

        def second_request():
            rotating.wait(timeout=5)
            middleware(object())
            second_request_done.set()

        with use_sqlite_database(self.kolibri_home / "db.sqlite3"), patch.object(
            InstanceIDModel,
            "get_or_create_current_instance",
            side_effect=current_instance_during_second_request,
        ), ThreadPoolExecutor(2) as executor:
            first = executor.submit(middleware, object())
            second = executor.submit(second_request)
            first.result()
            second.result()

        self.assertEqual(len(seen_keys), 2)
        self.assertNotIn(cloned_key, seen_keys)
