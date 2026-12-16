import io
import logging
import re
from contextlib import contextmanager
from numbers import Number

from kolibri.core.storage import private_storage

logger = logging.getLogger(__name__)

# Templates for the CSV export files. These are the single source of truth for
# both the storage path and the (translated) download filename.
USER_CSV_EXPORT_FILENAMES = {"user": "log_export/{}_{}_users.csv"}
LOGGER_CSV_EXPORT_FILENAMES = {
    "session": "log_export/{}_{}_content_session_logs_from_{}_to_{}.csv",
    "summary": "log_export/{}_{}_content_summary_logs_from_{}_to_{}.csv",
}
CSV_EXPORT_FILENAMES = {**LOGGER_CSV_EXPORT_FILENAMES, **USER_CSV_EXPORT_FILENAMES}

FALLBACK_FACILITY_NAME = "facility"

# Control characters, including newlines, are never valid in a filename or a
# response header.
_control_chars_regex = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_facility_name(name):
    """
    Make a facility name safe to use in a file path or a download filename.

    Path separators, ``..`` sequences and control characters are removed, but
    the name stays readable: spaces, punctuation such as ``;`` and non-ASCII
    letters are kept. An empty result falls back to a generic name.
    """
    name = _control_chars_regex.sub("", "" if name is None else str(name))
    name = name.replace("/", "").replace("\\", "")
    while ".." in name:
        name = name.replace("..", "")
    # Trailing dots and spaces are stripped by Windows, which would make the
    # file impossible to open under the name we recorded.
    name = name.strip().strip(".")
    return name or FALLBACK_FACILITY_NAME


def _date_part(value):
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value)[:10]


def get_csv_export_filepath(
    facility_name, facility_id, export_type, start_date=None, end_date=None
):
    """
    Build the storage path for a CSV export of ``export_type``.

    This is the single source of truth for export paths: the commands that
    write exports, the views that list and download them, and the cleanup task
    must all build the same path.
    """
    safe_name = sanitize_facility_name(facility_name)
    short_id = str(facility_id)[:4]
    if export_type == "user":
        return USER_CSV_EXPORT_FILENAMES[export_type].format(safe_name, short_id)
    return LOGGER_CSV_EXPORT_FILENAMES[export_type].format(
        safe_name, short_id, _date_part(start_date), _date_part(end_date)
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
