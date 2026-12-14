from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from django.db import connections

from kolibri.core.auth.test.helpers import PUBLISHED_SECRET_KEY
from kolibri.utils import conf
from kolibri.utils.stored_settings import get_or_create_secret_key
from kolibri.utils.stored_settings import get_or_create_setting
from kolibri.utils.stored_settings import get_secret_key_for_instance
from kolibri.utils.stored_settings import SECRET_KEY
from kolibri.utils.stored_settings import TABLE_NAME
from kolibri.utils.tests.helpers import run_in_kolibri_home
from kolibri.utils.tests.helpers import use_sqlite_database


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, tmp_path):
    if request.param == "sqlite":
        with use_sqlite_database(tmp_path / "db.sqlite3"):
            yield
        return
    if connections["default"].vendor != "postgresql":
        pytest.skip("Postgres is not the configured database")
    request.getfixturevalue("django_db_setup")
    test_database_name = connections["default"].settings_dict["NAME"]
    with patch.dict(conf.OPTIONS["Database"], {"DATABASE_NAME": test_database_name}):
        yield
    with request.getfixturevalue("django_db_blocker").unblock():
        with connections["default"].cursor() as cursor:
            cursor.execute(f"DROP TABLE IF EXISTS {TABLE_NAME}")


def _stored_value(name):
    return get_or_create_setting(name, lambda: pytest.fail(f"No {name} was stored"))


@pytest.mark.usefixtures("database")
def test_secret_key_is_high_entropy_and_not_the_published_key():
    key = get_or_create_secret_key()
    assert key != PUBLISHED_SECRET_KEY
    assert len(key) >= 50
    assert len(set(key)) >= 20


@pytest.mark.usefixtures("database")
def test_secret_key_is_stable_for_the_same_database():
    first = get_or_create_secret_key()
    assert get_or_create_secret_key() == first
    assert _stored_value(SECRET_KEY) == first


def test_secret_key_differs_between_databases(tmp_path):
    with use_sqlite_database(tmp_path / "one.sqlite3"):
        first = get_or_create_secret_key()
    with use_sqlite_database(tmp_path / "two.sqlite3"):
        second = get_or_create_secret_key()
    assert first != second


@pytest.mark.usefixtures("database")
def test_first_instance_check_keeps_the_existing_key():
    key = get_or_create_secret_key()
    assert get_secret_key_for_instance("instance") == key
    assert get_secret_key_for_instance("instance") == key


@pytest.mark.usefixtures("database")
def test_changed_instance_rotates_the_key():
    original = get_secret_key_for_instance("original")

    rotated = get_secret_key_for_instance("clone")

    assert rotated != original
    assert get_or_create_secret_key() == rotated
    assert get_secret_key_for_instance("clone") == rotated


@pytest.mark.usefixtures("database")
def test_simultaneous_instance_changes_rotate_the_key_once():
    original = get_secret_key_for_instance("original")
    workers = 16
    with ThreadPoolExecutor(workers) as executor:
        keys = set(
            executor.map(lambda _: get_secret_key_for_instance("clone"), range(workers))
        )
    assert keys == {_stored_value(SECRET_KEY)}
    assert original not in keys


@pytest.mark.usefixtures("database")
def test_concurrent_insert_converges_on_the_first_stored_value():
    def generate_while_another_process_stores_a_value():
        get_or_create_setting(SECRET_KEY, lambda: "stored-first")
        return "stored-second"

    value = get_or_create_setting(
        SECRET_KEY, generate_while_another_process_stores_a_value
    )

    assert value == "stored-first"
    assert get_or_create_secret_key() == "stored-first"


@pytest.mark.usefixtures("database")
def test_simultaneous_first_loads_converge_on_one_key():
    workers = 16
    with ThreadPoolExecutor(workers) as executor:
        keys = set(executor.map(lambda _: get_or_create_secret_key(), range(workers)))
    assert keys == {_stored_value(SECRET_KEY)}


def test_settings_load_leaves_the_database_alone(tmp_path):
    run_in_kolibri_home(
        tmp_path,
        "from django.conf import settings; settings.DATABASES",
        DJANGO_SETTINGS_MODULE="kolibri.deployment.default.settings.base",
    )

    assert not (tmp_path / "db.sqlite3").exists()
