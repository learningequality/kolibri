from argparse import ArgumentTypeError

import pytest

from kolibri.utils.uuids import uuid_argument
from kolibri.utils.uuids import uuid_list_argument

HEX_ID = "6b55d2a0d06c1499630b1c4cdf8fdd25"
OTHER_HEX_ID = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    "value",
    [
        HEX_ID,
        "6b55d2a0-d06c-1499-630b-1c4cdf8fdd25",
        "6B55D2A0D06C1499630B1C4CDF8FDD25",
    ],
)
def test_uuid_argument_returns_hex_form(value):
    assert uuid_argument(value) == HEX_ID


@pytest.mark.parametrize("value", ["notauuid", "", HEX_ID[:-1], HEX_ID + "0"])
def test_uuid_argument_names_malformed_value(value):
    with pytest.raises(ArgumentTypeError, match=f"'{value}' is not a valid UUID"):
        uuid_argument(value)


def test_uuid_list_argument_returns_hex_ids():
    assert uuid_list_argument(f"{HEX_ID},{OTHER_HEX_ID.upper()}") == [
        HEX_ID,
        OTHER_HEX_ID,
    ]


def test_uuid_list_argument_names_malformed_item():
    with pytest.raises(ArgumentTypeError, match="'notauuid' is not a valid UUID"):
        uuid_list_argument(f"{HEX_ID},notauuid")


def test_uuid_list_argument_rejects_empty_item():
    with pytest.raises(ArgumentTypeError, match="'' is not a valid UUID"):
        uuid_list_argument(f"{HEX_ID},")
