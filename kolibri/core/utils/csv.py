import io
import logging
import re
from contextlib import contextmanager
from numbers import Number

from kolibri.core.storage import private_storage

logger = logging.getLogger(__name__)

CSV_EXPORT_FILENAMES = {
    "session": "log_export/{}_{}_content_session_logs_from_{}_to_{}.csv",
    "summary": "log_export/{}_{}_content_summary_logs_from_{}_to_{}.csv",
    "user": "log_export/{}_{}_users.csv",
}

# Control characters, and the characters that Windows doesn't allow in
# filenames, which include the path separators of every platform.
unsafe_filename_chars_regex = re.compile(r'[\x00-\x1f\x7f-\x9f\\/:*?"<>|]')


def sanitize_for_filename(value):
    """
    Remove what could make a name lead to another directory or break a
    header, and keep the rest, including spaces and non-ASCII letters.
    """
    return re.sub(r"\.{2,}", "", unsafe_filename_chars_regex.sub("", value))


def get_csv_export_filename(export_type, facility, *dates):
    """
    Get the path in private storage of a facility's CSV export.
    :param export_type: a key of CSV_EXPORT_FILENAMES
    :param dates: for logs, the start and end dates as ISO strings
    """
    return CSV_EXPORT_FILENAMES[export_type].format(
        sanitize_for_filename(facility.name),
        facility.id[:4],
        *[date[:10] for date in dates],
    )


def validate_open_csv_params(storage_filepath, local_filepath):
    if storage_filepath is None and local_filepath is None:
        raise ValueError("Either storage_filepath or local_filepath must be provided")
    if storage_filepath and local_filepath:
        raise ValueError(
            "Only one of storage_filepath or local_filepath should be provided"
        )


@contextmanager
def open_csv_for_writing(storage_filepath=None, local_filepath=None):
    validate_open_csv_params(storage_filepath, local_filepath)

    if storage_filepath:
        # If the file does not exist, we need to create it and return it wrapped in a TextIOWrapper
        with io.BytesIO() as f:
            encoded_fh = io.TextIOWrapper(
                f,
                newline="",
                encoding="utf-8-sig",
                write_through=True,
                line_buffering=True,
            )
            yield encoded_fh
            encoded_fh.flush()
            if private_storage.exists(storage_filepath):
                private_storage.delete(storage_filepath)
            private_storage.save(storage_filepath, f)
        logger.info("CSV file %s saved", storage_filepath)
    else:
        with open(local_filepath, "w", newline="", encoding="utf-8-sig") as local_fh:
            yield local_fh
        logger.info("CSV file %s saved", local_filepath)


@contextmanager
def open_csv_for_reading(storage_filepath=None, local_filepath=None):
    validate_open_csv_params(storage_filepath, local_filepath)

    if storage_filepath:
        with private_storage.open(storage_filepath, "rb") as f:
            encoded_fh = io.TextIOWrapper(
                f,
                newline="",
                encoding="utf-8-sig",
                write_through=True,
                line_buffering=True,
            )
            yield encoded_fh
            encoded_fh.flush()
    else:
        with open(local_filepath, newline="", encoding="utf-8-sig") as local_fh:
            yield local_fh


negative_number_regex = re.compile("^-?[0-9,\\.]+$")
csv_injection_chars = {"@", "+", "-", "=", "|", "%", "\t", "\r"}


def sanitize(value):
    if value is None or isinstance(value, Number):
        return value

    value = str(value)
    if (
        value
        and value[0] in csv_injection_chars
        and not negative_number_regex.match(value)
    ):
        value = value.replace("|", "\\|")
        value = "'" + value
    return value


def output_mapper(obj, labels=None, output_mappings=None, exclude_fields=None):
    if exclude_fields is None:
        exclude_fields = set()
    mapped_obj = {}
    labels = labels or {}
    output_mappings = output_mappings or {}
    for header, label in labels.items():
        if header in output_mappings:
            mapped_obj[label] = sanitize(output_mappings[header](obj))
        elif header in obj:
            mapped_obj[label] = sanitize(obj[header])
    return mapped_obj
