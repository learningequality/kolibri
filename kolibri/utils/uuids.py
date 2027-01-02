import uuid
from argparse import ArgumentTypeError


def is_valid_uuid(uuid_to_test, version=None):
    """
    Check if uuid_to_test is a valid UUID.

    :param uuid_to_test: str
    :param version: int {1, 2, 3, 4} or None
    :return: True if uuid_to_test is from a valid UUID
    """
    try:
        if version:
            uuid_obj = uuid.UUID(uuid_to_test, version=version)
        else:
            uuid_obj = uuid.UUID(uuid_to_test)
    except (ValueError, AttributeError, TypeError):
        return False

    return uuid_obj.hex == uuid_to_test


def uuid_argument(value):
    """
    argparse type for an id argument. Lookups by id accept hyphenated and
    uppercase ids, so this does too, returning the hex form Kolibri stores.
    """
    hex_value = value.replace("-", "").lower()
    if not is_valid_uuid(hex_value):
        raise ArgumentTypeError(f"'{value}' is not a valid UUID")
    return hex_value


def uuid_list_argument(value):
    return [uuid_argument(item) for item in value.split(",")]
