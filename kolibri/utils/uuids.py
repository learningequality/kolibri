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


def uuid_arg(value):
    """argparse type that rejects anything that is not a Kolibri UUID."""
    if not is_valid_uuid(value):
        raise ArgumentTypeError(f"{value!r} is not a valid UUID")
    return value


def uuid_list_arg(value):
    """argparse type for comma-separated UUIDs, such as --node_ids."""
    return [uuid_arg(item) for item in value.split(",")]
