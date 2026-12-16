import argparse

import pytest
from django.core.management.base import CommandError

from kolibri.core.auth.management.commands.deletefacility import (
    Command as DeleteFacilityCommand,
)
from kolibri.core.auth.management.commands.deleteuser import (
    Command as DeleteUserCommand,
)
from kolibri.core.auth.management.commands.fullfacilitysync import (
    Command as FullFacilitySyncCommand,
)
from kolibri.core.auth.management.commands.recreatefacility import (
    Command as RecreateFacilityCommand,
)
from kolibri.core.auth.management.commands.registerfacility import (
    Command as RegisterFacilityCommand,
)
from kolibri.core.auth.management.commands.sync import Command as SyncCommand
from kolibri.core.content.management.commands.deletechannel import (
    Command as DeleteChannelCommand,
)
from kolibri.core.content.management.commands.deletecontent import (
    Command as DeleteContentCommand,
)
from kolibri.core.content.management.commands.exportcontent import (
    Command as ExportContentCommand,
)
from kolibri.utils.uuids import uuid_arg

HEX_ID = "a" * 32
DASHED_ID = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"

# command -> the other required arguments it needs before --facility is read
FACILITY_COMMANDS = {
    DeleteFacilityCommand: [],
    DeleteUserCommand: ["username"],
    RecreateFacilityCommand: [],
    RegisterFacilityCommand: ["token"],
    SyncCommand: [],
}

CHANNEL_COMMANDS = [
    DeleteChannelCommand,
    DeleteContentCommand,
    ExportContentCommand,
]


def parse(command, argv):
    """Parse argv the way `kolibri manage <command>` does."""
    name = command.__module__.rsplit(".", 1)[-1]
    return command().create_parser("kolibri", name).parse_args(argv)


def test_uuid_arg_accepts_hex_and_dashed_ids():
    assert uuid_arg(HEX_ID) == HEX_ID
    assert uuid_arg(DASHED_ID) == DASHED_ID


@pytest.mark.parametrize("value", ["", "notauuid", "1234", "aaaaaaaa"])
def test_uuid_arg_rejects_a_malformed_id(value):
    with pytest.raises(argparse.ArgumentTypeError):
        uuid_arg(value)


@pytest.mark.parametrize("command", FACILITY_COMMANDS)
def test_facility_argument_rejects_a_malformed_id(command):
    # Django's CommandParser turns this into a CommandError, so the command
    # exits with a one-line message instead of a ValueError traceback.
    with pytest.raises(CommandError):
        parse(command, FACILITY_COMMANDS[command] + ["--facility", "notauuid"])


@pytest.mark.parametrize("command", FACILITY_COMMANDS)
def test_facility_argument_accepts_a_valid_id(command):
    argv = FACILITY_COMMANDS[command] + ["--facility", HEX_ID]
    assert parse(command, argv).facility == HEX_ID


@pytest.mark.parametrize("command", CHANNEL_COMMANDS)
def test_channel_id_rejects_a_malformed_id(command):
    argv = ["notauuid"] if command is not ExportContentCommand else ["notauuid", "dest"]
    with pytest.raises(CommandError):
        parse(command, argv)


def test_full_facility_sync_flags_take_no_value():
    options = parse(FullFacilitySyncCommand, ["--no-push", "--no-pull"])
    assert options.no_push is True
    assert options.no_pull is True


def test_full_facility_sync_flag_rejects_a_value():
    with pytest.raises(CommandError):
        parse(FullFacilitySyncCommand, ["--no-push", "False"])
