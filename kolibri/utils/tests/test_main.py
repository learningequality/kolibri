"""
Tests for `kolibri.utils.main` module.
"""

import os
import subprocess
import sys
import unittest
from contextlib import contextmanager
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest
from django.conf import settings
from django.db.utils import OperationalError
from django.test import override_settings
from morango.models import InstanceIDModel

import kolibri
from kolibri import plugins
from kolibri.core.auth.test.helpers import PUBLISHED_SECRET_KEY
from kolibri.core.device.utils import rotate_secret_key_if_cloned
from kolibri.core.deviceadmin.utils import dbbackup
from kolibri.core.deviceadmin.utils import default_backup_folder
from kolibri.core.deviceadmin.utils import get_backup_files
from kolibri.utils import main
from kolibri.utils.conf import KOLIBRI_HOME
from kolibri.utils.migration_lock import MIGRATION_LOCK_FILE
from kolibri.utils.migration_lock import MigrationLockTimeout
from kolibri.utils.stored_settings import get_or_create_secret_key
from kolibri.utils.stored_settings import get_secret_key_for_instance
from kolibri.utils.tests.helpers import read_stored_secret_key
from kolibri.utils.tests.helpers import run_in_kolibri_home
from kolibri.utils.tests.helpers import use_sqlite_database
from kolibri.utils.version import truncate_version

# from django.conf import settings


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main._upgrades_after_django_setup")
@patch("kolibri.utils.main.get_version", return_value="")
@patch("kolibri.utils.main.update")
@patch("kolibri.utils.main.dbbackup")
def test_first_run(
    dbbackup, update, get_version, upgrades_after_django_setup, is_initialized
):
    """
    Tests that the first_run() function performs as expected
    """

    main.initialize()
    update.assert_called_once()
    dbbackup.assert_not_called()

    # Check that it got called for each default plugin
    assert set(plugins.config["INSTALLED_PLUGINS"]) == set(plugins.DEFAULT_PLUGINS)


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main._upgrades_after_django_setup")
@patch("kolibri.utils.main.get_version", return_value="0.0.1")
@patch("kolibri.utils.main.update")
def test_update(update, get_version, upgrades_after_django_setup, is_initialized):
    """
    Tests that update() function performs as expected
    """
    main.initialize()
    update.assert_called_once()


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main.get_version", return_value="0.0.1")
def test_update_exits_if_running(get_version, is_initialized):
    """
    Tests that update() function performs as expected
    """
    with patch("kolibri.utils.main.get_status"):
        try:
            main.initialize()
            pytest.fail("Update did not exit when Kolibri was already running")
        except SystemExit:
            pass


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main.update")
@patch(
    "kolibri.utils.main.migration_lock",
    side_effect=MigrationLockTimeout(MIGRATION_LOCK_FILE),
)
def test_initialize_exits_when_another_process_holds_the_lock_too_long(
    migration_lock, update, is_initialized
):
    with patch.object(main, "logger") as logger:
        with pytest.raises(SystemExit):
            main.initialize()
    update.assert_not_called()
    logger.error.assert_called_once()
    message = logger.error.call_args[0][0] % logger.error.call_args[0][1:]
    assert MIGRATION_LOCK_FILE in message
    assert "too long" in message


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
def test_initialize_updates_from_the_version_read_while_holding_the_lock(
    is_initialized,
):
    held = []
    received = []

    @contextmanager
    def lock_released_by_an_upgraded_process():
        held.append(True)
        yield
        held.pop()

    def read_version():
        return kolibri.__version__ if held else "0.0.1"

    def recorder(step):
        def record(updated, version):
            received.append((step, bool(held), updated, version))

        return record

    with patch.object(main, "migration_lock", lock_released_by_an_upgraded_process):
        with patch.object(main, "get_version", read_version):
            with patch.object(
                main, "_upgrades_before_django_setup", recorder("before setup")
            ):
                with patch.object(main, "_run_updates", recorder("run updates")):
                    main.initialize()

    assert received == [
        ("before setup", True, False, kolibri.__version__),
        ("run updates", True, False, kolibri.__version__),
    ]


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main._run_updates")
@patch("kolibri.utils.main.migration_lock")
def test_initialize_skips_lock_when_skip_update(
    migration_lock, run_updates, is_initialized
):
    main.initialize(skip_update=True)
    migration_lock.assert_not_called()
    run_updates.assert_not_called()


@pytest.mark.django_db(transaction=True)
def test_version_updated():
    """
    Tests our db backup logic: version_updated gets any change, backup gets only non-dev changes
    """
    assert main.version_updated("0.10.0", "0.10.1")
    assert not main.version_updated("0.10.0", "0.10.0")
    assert not main.should_back_up("0.10.0-dev0", "")
    assert not main.should_back_up("0.10.0-dev0", "0.10.0")
    assert not main.should_back_up("0.10.0", "0.10.0-dev0")
    assert not main.should_back_up("0.10.0-dev0", "0.10.0-dev0")


@pytest.mark.django_db(transaction=True)
@unittest.skipIf(
    True,
    # TODO: rtibbles - reinstate and fix test
    # getattr(settings, "DATABASES")["default"]["ENGINE"] != "django.db.backends.sqlite3",
    "SQLite only test",
)
def test_conditional_backup():
    """
    Tests our db backup logic: conditional_backup, remove all backups
    """
    default_path = default_backup_folder()
    try:
        os.rmdir(default_path)
    except OSError:
        pass
    os.mkdir(default_path)

    # Making few backups
    dbbackup("0.11.0")
    dbbackup("0.11.1")
    dbbackup("0.11.2")
    dbbackup("0.11.3")
    dbbackup("0.11.4")
    dbbackup("0.13.1")
    dbbackup("0.13.2")
    dbbackup("0.13.3")
    dbbackup("0.13.4")
    dbbackup("0.13.5")

    # set the version to the current version + 1
    version = truncate_version(kolibri.__version__)
    higher_version = [str(int(x) + 1) for x in version.split(".")]
    higher_version = ".".join(higher_version)
    # calling function for conditional backup
    main.conditional_backup("0.11.1", higher_version)

    backups_after = get_backup_files()
    # checking if delete is working properly in the conditional_backup
    assert len(backups_after) == 2
    # ensure the db reference is also referring to a higher number
    higher_db_version = "db-v" + higher_version
    assert higher_db_version in backups_after[0]


@pytest.mark.django_db(transaction=True)
@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main._upgrades_after_django_setup")
@patch("kolibri.utils.main.get_version", return_value=kolibri.__version__)
@patch("kolibri.utils.main.update")
@patch("kolibri.utils.main.dbbackup")
def test_update_no_version_change(
    dbbackup, update, get_version, upgrades_after_django_setup, is_initialized
):
    """
    Tests that when the version doesn't change, we are not doing things we
    shouldn't
    """
    main.initialize()
    update.assert_not_called()
    dbbackup.assert_not_called()


@pytest.mark.skipif(
    "sqlite3" not in settings.DATABASES["default"]["ENGINE"],
    reason="Not applicable in postgres",
)
@patch("kolibri.utils.main.shutil.copyfile")
@patch("kolibri.utils.main.os.path.exists", return_value=False)
def test_copy_preseeded_db_uses_target_basename(mock_exists, mock_copyfile):
    """
    Regression test: _copy_preseeded_db should derive the source filename
    from the target path's basename (e.g. 'db.sqlite3' for the default
    database), not from db_name + '.sqlite3' (which would be 'default.sqlite3').
    """
    mock_dist = MagicMock()
    mock_dist.__file__ = os.path.join("/fake", "dist", "__init__.py")

    with patch.dict("sys.modules", {"kolibri.dist": mock_dist}):
        main._copy_preseeded_db("default")

        expected_source = os.path.abspath(
            os.path.join(
                os.path.dirname(__file__), "..", "..", "dist", "home", "db.sqlite3"
            )
        )
        mock_copyfile.assert_called_once_with(
            expected_source,
            os.path.join(KOLIBRI_HOME, "db.sqlite3"),
        )


@patch("kolibri.plugins.registry.is_initialized", return_value=False)
@patch("kolibri.utils.main._upgrades_after_django_setup")
@patch("kolibri.utils.main._migrate_databases")
@patch("kolibri.utils.main.version_updated")
def test_migrate_if_unmigrated(
    version_updated, _migrate_databases, _upgrades_after_django_setup, is_initialized
):
    # No matter what, ensure that version_updated returns False
    version_updated.return_value = False

    with patch.object(
        InstanceIDModel, "get_or_create_current_instance"
    ) as get_or_create_current_instance:
        get_or_create_current_instance.side_effect = OperationalError("Test")
        main.initialize()
        _migrate_databases.assert_called_once()


def test_manage_command_initializes_a_fresh_home(tmp_path):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("KOLIBRI_DATABASE_")
    }
    result = subprocess.run(
        [sys.executable, "-m", "kolibri", "manage", "help"],
        env={**env, "KOLIBRI_HOME": str(tmp_path)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        timeout=300,
    )
    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "updated,version",
    [
        (True, ""),
        (True, "0.17.0"),
        (False, kolibri.__version__),
    ],
    ids=["fresh install", "upgrade", "restart"],
)
def test_pre_django_setup_does_not_load_settings(tmp_path, updated, version):
    output = run_in_kolibri_home(
        tmp_path,
        "from django.conf import settings; "
        "from kolibri.utils import main; "
        f"main._upgrades_before_django_setup({updated!r}, {version!r}); "
        "print('settings configured:', settings.configured)",
        DJANGO_SETTINGS_MODULE="settings_must_not_be_loaded",
    )

    assert "settings configured: False" in output


def _initialize_secret_key(
    kolibri_home,
    skip_update=True,
    settings_module="kolibri.deployment.default.settings.base",
    setup="",
    **env,
):
    output = run_in_kolibri_home(
        kolibri_home,
        f"{setup}"
        "from kolibri.utils import main; "
        f"main.initialize(skip_update={skip_update!r}); "
        "from django.conf import settings; "
        "print(settings.SECRET_KEY)",
        DJANGO_SETTINGS_MODULE=settings_module,
        **env,
    )
    return output.strip().splitlines()[-1]


def test_initialize_loads_the_stored_secret_key(tmp_path):
    key = _initialize_secret_key(tmp_path)

    assert key != PUBLISHED_SECRET_KEY
    assert key == read_stored_secret_key(tmp_path)
    assert _initialize_secret_key(tmp_path) == key


def test_initialize_without_updates_rotates_the_secret_key_of_a_cloned_database(
    tmp_path,
):
    with use_sqlite_database(tmp_path / "db.sqlite3"):
        get_secret_key_for_instance("instance-the-database-was-cloned-from")
        cloned_key = get_or_create_secret_key()

    key = _initialize_secret_key(
        tmp_path,
        setup="import kolibri, django; django.setup(); "
        "from django.core.management import call_command; "
        "call_command('migrate', 'morango', verbosity=0); ",
    )

    assert key != cloned_key
    assert key == read_stored_secret_key(tmp_path)


def test_initialize_keeps_a_secret_key_set_by_the_settings_module(tmp_path):
    settings_dir = tmp_path / "settings"
    settings_dir.mkdir()
    (settings_dir / "configured_key_settings.py").write_text(
        "from kolibri.deployment.default.settings.base import *\n"
        "SECRET_KEY = 'configured-key'\n"
    )
    kolibri_home = tmp_path / "home"
    kolibri_home.mkdir()

    key = _initialize_secret_key(
        kolibri_home,
        skip_update=False,
        settings_module="configured_key_settings",
        PYTHONPATH=os.pathsep.join(
            filter(None, [str(settings_dir), os.environ.get("PYTHONPATH")])
        ),
    )

    assert key == "configured-key"


@pytest.mark.django_db
@override_settings()
def test_cloned_instance_gets_a_new_secret_key(tmp_path):
    def start_as(instance_id):
        with patch.object(
            InstanceIDModel,
            "get_or_create_current_instance",
            return_value=(MagicMock(id=instance_id), False),
        ):
            rotate_secret_key_if_cloned()
        return settings.SECRET_KEY

    with use_sqlite_database(tmp_path / "db.sqlite3"):
        original_key = start_as("original")
        assert start_as("original") == original_key

        clone_key = start_as("clone")

    assert clone_key != original_key
    assert clone_key == read_stored_secret_key(tmp_path)
