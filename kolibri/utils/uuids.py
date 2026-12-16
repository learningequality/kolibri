import argparse
import uuid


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
    """argparse type for an id, so a malformed id is a usage error.

    argparse reports an ArgumentTypeError as a usage message and exits with a
    non-zero status, so a command rejects a malformed id before it runs instead
    of failing wherever the id is first used.
    """
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as e:
        raise argparse.ArgumentTypeError(f"'{value}' is not a valid id") from e
    return value
