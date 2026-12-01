"""
Tests for `kolibri.utils.server` module.
"""

import os
import sys
import threading
from subprocess import CalledProcessError
from unittest import mock
from unittest import TestCase

import pytest
from django.db import connections
from django.db import DatabaseError
from django.db import router

from kolibri.core.discovery.models import LocalHostname
from kolibri.core.tasks.worker import WorkerSupervisor
from kolibri.utils import server
from kolibri.utils.conf import OPTIONS
from kolibri.utils.constants import installation_types


class TestServerInstallation:
    @mock.patch("sys.argv", ["kolibri-0.9.3.pex", "start"])
    def test_pex(self):
        install_type = server.installation_type()
        assert install_type == installation_types.PEX

    def test_dev(self):
        with mock.patch("os.environ", {"KOLIBRI_DEVELOPER_MODE": "True"}):
            install_type = server.installation_type()
            assert install_type == "devserver"

    @mock.patch("sys.argv", ["/usr/lib/kolibri/kolibri", "start"])
    @mock.patch("os.environ", {"KOLIBRI_INSTALLER_VERSION": "1.0"})
    def test_dpkg(self):
        with mock.patch("kolibri.utils.server.check_output", return_value=""):
            install_type = server.installation_type()
            assert install_type == installation_types.install_type_map[
                installation_types.DEB
            ].format("1.0")

    @mock.patch("sys.argv", ["/usr/lib/kolibri/kolibri", "start"])
    def test_dpkg_version(self):
        DPKG_OUTPUT = """
        Package: kolibri
        Status: install ok installed
        Priority: optional
        Section: education
        Architecture: all
        Source: kolibri-source
        Version: 0.15.0~beta2-0ubuntu1
        Depends: python3 (>= 3.4), python3-pkg-resources, adduser
        Recommends: python3-cryptography (>= 1.2.3)
        """
        with mock.patch("kolibri.utils.server.check_output", return_value=DPKG_OUTPUT):
            install_type = server.installation_type()
            assert install_type == installation_types.install_type_map[
                installation_types.DEB
            ].format("0.15.0~beta2-0ubuntu1")

    @mock.patch("sys.argv", ["/usr/lib/kolibri/kolibri", "start"])
    @mock.patch("os.environ", {"KOLIBRI_INSTALLER_VERSION": "1.0"})
    def test_apt(apt):
        with mock.patch("kolibri.utils.server.check_output", return_value="any repo"):
            install_type = server.installation_type()
            assert install_type == installation_types.install_type_map[
                installation_types.DEB
            ].format("1.0")

    @mock.patch("sys.argv", ["/usr/lib/kolibri/kolibri", "start"])
    @mock.patch("sys.path", ["/usr/lib/python3/dist-packages"])
    def test_deb_launcher_without_dpkg_package_is_whl(self):
        with mock.patch(
            "kolibri.utils.server.check_output",
            side_effect=FileNotFoundError,
        ):
            install_type = server.installation_type()
        assert (
            install_type == installation_types.install_type_map[installation_types.WHL]
        )

    @mock.patch("sys.argv", ["uwsgi"])
    @mock.patch("sys.path", ["/usr/lib/python3/dist-packages"])
    def test_uwsgi_without_dpkg_package_is_whl(self):
        def dpkg_status(args, **kwargs):
            if args == ["dpkg", "-s", "kolibri"]:
                raise CalledProcessError(1, args)
            return ""

        with mock.patch(
            "kolibri.utils.server.check_output",
            side_effect=dpkg_status,
        ):
            install_type = server.installation_type()
        assert (
            install_type == installation_types.install_type_map[installation_types.WHL]
        )

    @mock.patch("sys.argv", ["/usr/local/bin/kolibri", "start"])
    def test_whl(self):
        install_type = server.installation_type()
        assert (
            install_type == installation_types.install_type_map[installation_types.WHL]
        )


class TestServerServices:
    @mock.patch("kolibri.core.analytics.tasks.schedule_ping")
    @mock.patch("kolibri.core.tasks.main.initialize_workers")
    @mock.patch(
        "kolibri.core.discovery.utils.network.broadcast.NetworkDiscoveryBackend"
    )
    def test_required_services_initiate_on_start(
        self,
        mock_network_discovery_backend,
        initialize_workers,
        schedule_ping,
    ):
        # Start server services
        services_plugin = server.ServicesPlugin(mock.MagicMock(name="bus"))
        services_plugin.START()

        # Do we initialize workers when services start?
        initialize_workers.assert_called_once()

        mock_network_discovery_backend.assert_not_called()

    def test_services_shutdown_on_stop(self):
        # Initialize and ready services plugin for testing
        services_plugin = server.ServicesPlugin(mock.MagicMock(name="bus"))

        services_plugin.worker = mock.MagicMock(
            name="worker", spec_set=WorkerSupervisor
        )

        # Now, let us stop services plugin
        services_plugin.STOP()

        # Do we shutdown workers correctly?
        assert services_plugin.worker.shutdown.call_count == 1
        assert services_plugin.worker.mock_calls == [
            mock.call.shutdown(wait=True),
        ]


class TestProcessHookWiring:
    @mock.patch("kolibri.utils.server.KolibriProcessHook")
    def test_hooks_subscribe_on_services_bus(self, mock_process_hook, tmp_path):
        # Process hooks must wire onto the services bus, not only the full server
        # bus, so plugins like task scheduling run under `kolibri services` too.
        plugin = mock.MagicMock()
        hook = mock.MagicMock()
        hook.MagicBusPluginClass.return_value = plugin
        mock_process_hook.registered_hooks = [hook]

        bus = server.KolibriServicesProcessBus(pid_file=str(tmp_path / "pid"))

        hook.MagicBusPluginClass.assert_called_once_with(bus)
        plugin.subscribe.assert_called_once_with()


class TestSignalStop:
    def test_running_server_exits(self, tmp_path):
        bus = mock.MagicMock()
        with mock.patch.object(
            server, "PROCESS_CONTROL_FLAG", str(tmp_path / "process_control.flag")
        ):
            plugin = server.ProcessControlPlugin(bus)
            plugin.thread = mock.MagicMock()
            assert server.signal_stop()
            plugin.run()
        bus.transition.assert_called_once_with("EXITED")


class TestPIDPluginSetPidFile:
    @pytest.fixture
    def bus(self, tmp_path):
        bus = mock.MagicMock()
        bus.pid_file = str(tmp_path / "server.pid")
        bus.port = 8080
        bus.zip_port = 8081
        return bus

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="Windows refuses os.replace onto an open file, so the write falls back to in-place",
    )
    def test_pid_file_stays_readable_while_concurrently_rewritten(self, bus):
        plugin = server.PIDPlugin(bus)
        writes_done = threading.Event()
        read_statuses = set()
        write_errors = []

        def write_repeatedly():
            try:
                for _ in range(300):
                    plugin.set_pid_file(server.STATUS_RUNNING)
            except Exception as e:
                write_errors.append(e)

        def read_until_writes_done():
            while not writes_done.is_set():
                read_statuses.add(server._read_pid_file(bus.pid_file)[3])

        reader = threading.Thread(target=read_until_writes_done)
        writers = [threading.Thread(target=write_repeatedly) for _ in range(2)]
        reader.start()
        for writer in writers:
            writer.start()
        for writer in writers:
            writer.join()
        writes_done.set()
        reader.join()

        assert write_errors == []
        assert server.STATUS_PID_FILE_INVALID not in read_statuses

    @mock.patch.object(server, "PID_FILE_REPLACE_TIMEOUT", 0)
    def test_persistently_refused_replace_still_writes_pid_file(self, bus, tmp_path):
        plugin = server.PIDPlugin(bus)

        with mock.patch.object(server.os, "replace", side_effect=PermissionError):
            plugin.set_pid_file(server.STATUS_RUNNING)

        assert server._read_pid_file(bus.pid_file) == (
            os.getpid(),
            bus.port,
            bus.zip_port,
            server.STATUS_RUNNING,
        )
        assert os.listdir(tmp_path) == ["server.pid"]

    def test_briefly_refused_replace_still_replaces_pid_file(self, bus):
        plugin = server.PIDPlugin(bus)
        original_inode = os.stat(bus.pid_file).st_ino
        real_replace = os.replace
        refusals = [PermissionError, PermissionError]

        def replace_after_refusals(src, dst):
            if refusals:
                raise refusals.pop()
            real_replace(src, dst)

        with mock.patch.object(server.os, "replace", replace_after_refusals):
            plugin.set_pid_file(server.STATUS_RUNNING)

        assert os.stat(bus.pid_file).st_ino != original_inode
        assert server._read_pid_file(bus.pid_file)[3] == server.STATUS_RUNNING

    def test_failed_replace_leaves_no_temp_file(self, bus, tmp_path):
        plugin = server.PIDPlugin(bus)

        with mock.patch.object(server.os, "replace", side_effect=OSError):
            with pytest.raises(OSError):
                plugin.set_pid_file(server.STATUS_RUNNING)

        assert os.listdir(tmp_path) == ["server.pid"]


class TestZeroConfPlugin:
    @mock.patch("kolibri.core.discovery.utils.network.search.NetworkLocationListener")
    @mock.patch(
        "kolibri.core.discovery.utils.network.broadcast.build_broadcast_instance"
    )
    @mock.patch(
        "kolibri.core.discovery.utils.network.broadcast.NetworkDiscoveryBackend"
    )
    def test_required_services_initiate_on_start(
        self, mock_network_discovery_backend, mock_build_instance, *args
    ):
        # Start zeroconf services
        zeroconf_plugin = server.ZeroConfPlugin(mock.MagicMock(name="bus"), 1234)
        zeroconf_plugin.START()

        mock_network_discovery_backend.assert_not_called()

        zeroconf_plugin.SERVING(1234)
        zeroconf_plugin.RUN()

        # Do we register ourselves on zeroconf?
        mock_network_discovery_backend.assert_called()
        mock_network_discovery_backend().start_broadcast.assert_called_once_with()
        mock_build_instance.assert_called_once_with(1234)

        zeroconf_plugin.STOP()

    @mock.patch(
        "kolibri.core.discovery.utils.network.broadcast.NetworkDiscoveryBackend"
    )
    def test_services_shutdown_on_stop(self, mock_network_discovery_backend):
        zeroconf_plugin = server.ZeroConfPlugin(mock.MagicMock(name="bus"), 1234)
        backend = mock_network_discovery_backend()
        zeroconf_plugin.backend = backend
        # Now, let us stop services plugin
        zeroconf_plugin.STOP()

        # Do we unregister ourselves from zeroconf network?
        backend.stop_broadcast.assert_called_once()

    def test_monitor_tick_before_backend_created_is_noop(self):
        # the monitor thread starts on START, one transition before RUN builds
        # the backend
        zeroconf_plugin = server.ZeroConfPlugin(mock.MagicMock(name="bus"), 1234)
        assert zeroconf_plugin.backend is None
        zeroconf_plugin.run()

    def test_monitor_tick_updates_the_broadcast(self):
        zeroconf_plugin = server.ZeroConfPlugin(mock.MagicMock(name="bus"), 1234)
        backend = mock.Mock()
        zeroconf_plugin.backend = backend
        zeroconf_plugin.run()
        backend.update_broadcast.assert_called_once_with()


@pytest.mark.django_db(databases="__all__", transaction=True)
class TestGetLocalHostnames:
    def test_no_hostnames_stored(self):
        assert server.get_local_hostnames() == []

    def test_returns_stored_hostnames(self):
        LocalHostname.objects.create(hostname="kolibri.local")
        LocalHostname.objects.create(hostname="tonyslaptop.local")
        assert set(server.get_local_hostnames()) == {
            "kolibri.local",
            "tonyslaptop.local",
        }

    def test_no_hostnames_when_table_missing(self):
        connection = connections[router.db_for_read(LocalHostname)]
        with connection.schema_editor() as editor:
            editor.delete_model(LocalHostname)
        try:
            assert server.get_local_hostnames() == []
        finally:
            with connection.schema_editor() as editor:
                editor.create_model(LocalHostname)

    def test_other_database_errors_propagate(self):
        connection = connections[router.db_for_read(LocalHostname)]
        table = connection.ops.quote_name(LocalHostname._meta.db_table)
        with connection.schema_editor() as editor:
            editor.delete_model(LocalHostname)
            editor.execute(f"CREATE TABLE {table} (id integer)")
        try:
            with pytest.raises(DatabaseError):
                server.get_local_hostnames()
        finally:
            with connection.schema_editor() as editor:
                editor.execute(f"DROP TABLE {table}")
                editor.create_model(LocalHostname)


class GetUrlsTestCase(TestCase):
    @mock.patch.object(server, "get_local_hostnames")
    @mock.patch.object(server, "_get_local_ips")
    def test_get_urls__includes_local_hostnames(self, mock_ips, mock_hostnames):
        mock_ips.return_value = ["10.0.0.5"]
        mock_hostnames.return_value = ["kolibri.local", "tonyslaptop.local"]
        with mock.patch.dict(OPTIONS["Deployment"], {"LISTEN_ADDRESS": "0.0.0.0"}):
            status, urls = server.get_urls(listen_port=1234)
        self.assertEqual(server.STATUS_RUNNING, status)
        self.assertIn("http://10.0.0.5:1234/", urls)
        self.assertIn("http://kolibri.local:1234/", urls)
        self.assertIn("http://tonyslaptop.local:1234/", urls)

    @mock.patch.object(server, "get_local_hostnames")
    def test_get_urls__no_local_hostnames(self, mock_hostnames):
        mock_hostnames.return_value = []
        with mock.patch.dict(OPTIONS["Deployment"], {"LISTEN_ADDRESS": "127.0.0.1"}):
            _status, urls = server.get_urls(listen_port=1234)
        self.assertEqual(["http://127.0.0.1:1234/"], urls)

    @mock.patch.object(server, "get_local_hostnames")
    @mock.patch.object(server, "_get_local_ips")
    def test_get_urls__local_hostnames_survive_ip_enumeration_failure(
        self, mock_ips, mock_hostnames
    ):
        mock_ips.side_effect = RuntimeError()
        mock_hostnames.return_value = ["kolibri.local"]
        with mock.patch.dict(OPTIONS["Deployment"], {"LISTEN_ADDRESS": "0.0.0.0"}):
            status, urls = server.get_urls(listen_port=1234)
        self.assertEqual(server.STATUS_RUNNING, status)
        self.assertEqual(["http://kolibri.local:1234/"], urls)


@mock.patch(
    "kolibri.utils.server._read_pid_file", return_value=((None, None, None, None))
)
class ServerInitializationTestCase(TestCase):
    @mock.patch("kolibri.utils.server.logger.error")
    @mock.patch("kolibri.utils.server.wait_for_free_port")
    def test_port_occupied(self, wait_for_port_mock, logging_mock, read_pid_file_mock):
        wait_for_port_mock.side_effect = OSError
        with self.assertRaises(server.PortOccupied):
            server._port_check("8080")
        logging_mock.assert_called()

    @mock.patch("kolibri.utils.server.logger.error")
    @mock.patch("kolibri.utils.server.wait_for_free_port")
    def test_port_occupied_socket_activation(
        self, wait_for_port_mock, logging_mock, read_pid_file_mock
    ):
        wait_for_port_mock.side_effect = OSError
        # LISTEN_PID environment variable would be set if using socket activation
        with mock.patch.dict(os.environ, {"LISTEN_PID": "1234"}):
            server._port_check("8080")
            logging_mock.assert_not_called()

    @mock.patch("kolibri.utils.server.logger.error")
    @mock.patch("kolibri.utils.server.wait_for_free_port")
    def test_port_zero_zip_port_zero(
        self, wait_for_port_mock, logging_mock, read_pid_file_mock
    ):
        wait_for_port_mock.side_effect = OSError
        server._port_check(0)
        logging_mock.assert_not_called()

    @mock.patch("kolibri.utils.server.pid_exists")
    def test_unclean_shutdown(self, pid_exists_mock, read_pid_file_mock):
        pid_exists_mock.return_value = False
        read_pid_file_mock.return_value = (1000, 8000, 8001, server.STATUS_RUNNING)
        with mock.patch.object(server.KolibriProcessBus, "run") as run_mock:
            server.start()
            run_mock.assert_called()

    @mock.patch("kolibri.utils.server.pid_exists")
    @mock.patch("kolibri.utils.server.wait_for_free_port")
    def test_server_running(
        self, wait_for_port_mock, pid_exists_mock, read_pid_file_mock
    ):
        wait_for_port_mock.side_effect = OSError
        pid_exists_mock.return_value = True
        read_pid_file_mock.return_value = (1000, 8000, 8001, server.STATUS_RUNNING)
        with self.assertRaises(server.PortOccupied):
            server.start(port=8000)


class ServerSignalHandlerTestCase(TestCase):
    @mock.patch("kolibri.utils.server.os.getpid")
    @mock.patch("kolibri.utils.server.BaseSignalHandler._handle_signal")
    def test_signal_different_pid(self, handle_signal_mock, getpid_mock):
        getpid_mock.return_value = 1235
        signal_handler = server.SignalHandler(mock.MagicMock())
        signal_handler.process_pid = 1234
        signal_handler._handle_signal()
        handle_signal_mock.assert_not_called()

    @mock.patch("kolibri.utils.server.os.getpid")
    @mock.patch("kolibri.utils.server.BaseSignalHandler._handle_signal")
    def test_signal_same_pid(self, handle_signal_mock, getpid_mock):
        pid = 1234
        getpid_mock.return_value = pid
        signal_handler = server.SignalHandler(mock.MagicMock())
        signal_handler.process_pid = pid
        signal_handler._handle_signal()
        handle_signal_mock.assert_called()

    def test_signal_subscribe(self):
        bus_mock = mock.MagicMock()
        signal_handler = server.SignalHandler(bus_mock)
        signal_handler.subscribe()
        bus_mock.subscribe.assert_called_with("ENTER", signal_handler.ENTER)


class TestBaseKolibriProcessBusPorts:
    @pytest.fixture(autouse=True)
    def _isolate_bus(self):
        with mock.patch.object(server, "PIDPlugin"), mock.patch.object(
            server, "LogPlugin"
        ), mock.patch.object(
            server.SystemdNotifyPlugin, "is_supported", return_value=False
        ):
            yield

    def test_ports_default_to_options(self):
        with mock.patch.dict(
            OPTIONS["Deployment"], {"HTTP_PORT": 1234, "ZIP_CONTENT_PORT": 5678}
        ):
            bus = server.BaseKolibriProcessBus()
        assert bus.port == 1234
        assert bus.zip_port == 5678

    def test_missing_zip_port_falls_back_to_option(self):
        with mock.patch.dict(OPTIONS["Deployment"], {"ZIP_CONTENT_PORT": 5678}):
            bus = server.BaseKolibriProcessBus(port=9000)
        assert bus.port == 9000
        assert bus.zip_port == 5678

    def test_explicit_zero_ports_are_kept(self):
        with mock.patch.dict(
            OPTIONS["Deployment"], {"HTTP_PORT": 1234, "ZIP_CONTENT_PORT": 5678}
        ):
            bus = server.BaseKolibriProcessBus(port=0, zip_port=0)
        assert bus.port == 0
        assert bus.zip_port == 0


class TestAppInstallationTypes:
    @pytest.mark.parametrize(
        "installation_type, expected",
        [
            (installation_types.WINDOWS_APP, "Windows App"),
            (installation_types.MACOS, "Mac"),
            (installation_types.APK, "apk"),
        ],
    )
    def test_bare_name_without_installer_version(self, installation_type, expected):
        with mock.patch("os.environ", {"KOLIBRI_INSTALLATION_TYPE": installation_type}):
            assert server.installation_type() == expected

    def test_flatpak_reports_installer_version(self):
        environ = {
            "KOLIBRI_INSTALLATION_TYPE": installation_types.FLATPAK,
            "KOLIBRI_INSTALLER_VERSION": "1.2.3",
        }
        with mock.patch("os.environ", environ):
            assert server.installation_type() == "Flatpak - 1.2.3"

    def test_docker_ignores_installer_version(self):
        environ = {
            "KOLIBRI_INSTALLATION_TYPE": installation_types.DOCKER,
            "KOLIBRI_INSTALLER_VERSION": "1.2.3",
        }
        with mock.patch("os.environ", environ):
            assert server.installation_type() == "docker"
