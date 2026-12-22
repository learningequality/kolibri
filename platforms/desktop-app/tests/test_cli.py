from unittest import mock

import pytest
from click.testing import CliRunner

from kolibri.utils import server
from kolibri_app.cli import main

BLOCKED_COMMANDS = ["start", "stop", "restart", "services"]


@pytest.fixture
def server_calls():
    with (
        mock.patch.object(server, "start") as start,
        mock.patch.object(server, "stop") as stop,
        mock.patch.object(server, "restart_and_wait") as restart,
        mock.patch("kolibri.utils.cli.initialize"),
        mock.patch("kolibri.utils.cli.setup_logging"),
    ):
        yield [start, stop, restart]


@pytest.mark.parametrize("command", BLOCKED_COMMANDS)
@pytest.mark.parametrize("args", [[], ["--port", "8080"], ["--help"]])
def test_server_command_points_to_the_app(server_calls, command, args):
    result = CliRunner().invoke(main, [command, *args])

    assert result.exit_code == 1
    assert f"`kolibri {command}`" in result.output
    assert "Use the Kolibri app" in result.output
    for call in server_calls:
        call.assert_not_called()


def test_status_is_not_blocked():
    with (
        mock.patch("kolibri.utils.cli.initialize"),
        mock.patch("kolibri.utils.cli.get_version", return_value="0.20.0"),
        mock.patch.object(
            server,
            "get_urls",
            return_value=(server.STATUS_RUNNING, ["http://127.0.0.1:1234"]),
        ),
    ):
        result = CliRunner().invoke(main, ["status"])

    assert result.exit_code == server.STATUS_RUNNING
    assert "http://127.0.0.1:1234" in result.output


def test_manage_is_not_blocked():
    with (
        mock.patch("kolibri.utils.cli.initialize"),
        mock.patch("kolibri.utils.cli.execute_from_command_line") as execute,
    ):
        result = CliRunner().invoke(main, ["manage", "deletefacility", "--noinput"])

    assert result.exit_code == 0
    execute.assert_called_once_with(["kolibri manage", "deletefacility", "--noinput"])
