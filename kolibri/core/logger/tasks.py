from django.core.management import call_command
from rest_framework import serializers

from kolibri.core.auth.management.commands.bulkexportusers import (
    CSV_EXPORT_FILENAMES as USER_CSV_EXPORT_FILENAMES,
)
from kolibri.core.auth.models import Facility
from kolibri.core.logger.csv_export import CSV_EXPORT_FILENAMES
from kolibri.core.logger.models import GenerateCSVLogRequest
from kolibri.core.storage import private_storage
from kolibri.core.tasks.decorators import register_task
from kolibri.core.tasks.permissions import IsAdminForJob
from kolibri.core.tasks.validation import JobValidator

LOGS_CLEANUP_JOB_ID = "18"


def get_filepath(log_type, facility_id, start_date, end_date):
    facility = Facility.objects.get(id=facility_id)
    return CSV_EXPORT_FILENAMES[log_type].format(
        facility.name, facility.id[:4], start_date[:10], end_date[:10]
    )


def format_log_request_date(date):
    return "" if date is None else date.strftime("%Y-%m-%d")


def get_valid_logs_csv_filenames():
    """
    Returns a set of valid filenames that should exist
    based on the objects stored in GenerateCSVLogRequest.
    Any other files except these filenames should be removed.
    """
    valid_filenames_set = set()
    log_requests = GenerateCSVLogRequest.objects.all()
    for log_request in log_requests:
        full_path = get_filepath(
            log_request.log_type,
            log_request.facility_id,
            format_log_request_date(log_request.selected_start_date),
            format_log_request_date(log_request.selected_end_date),
        )
        valid_filenames_set.add(full_path)
    return valid_filenames_set


def get_valid_users_csv_filenames():
    """
    Returns a set of valid filenames that should exist
    based on the objects stored in Facility.
    """
    valid_filenames_set = set()
    facilities = Facility.objects.values("id", "name").all()
    for facility in facilities:
        file_name = USER_CSV_EXPORT_FILENAMES["user"].format(
            facility["name"], facility["id"][:4]
        )
        valid_filenames_set.add(file_name)
    return valid_filenames_set


def get_valid_filenames():
    """
    Returns a union set of valid filenames
    for log exports and users csv exports.
    These filenames are valid and will not be
    cleaned from log_exports_cleanup.
    """
    valid_logs_filenames = get_valid_logs_csv_filenames()
    valid_users_filenames = get_valid_users_csv_filenames()
    return valid_logs_filenames.union(valid_users_filenames)


class ExportLogCSVValidator(JobValidator):
    facility = serializers.PrimaryKeyRelatedField(
        queryset=Facility.objects.all(), required=False
    )
    start_date = serializers.CharField()
    end_date = serializers.CharField()
    locale = serializers.CharField(required=False)

    def validate(self, data):
        facility = data.get("facility", None)
        start_date = data.get("start_date", None)
        end_date = data.get("end_date", None)
        locale = data.get("locale", None)

        if facility is None and "user" in self.context:
            facility = self.context["user"].facility
        elif facility is None:
            raise serializers.ValidationError(
                "Facility must be specified when no user is available."
            )
        if not start_date or not end_date:
            raise serializers.ValidationError(
                f"Start {start_date} and End {end_date} date values are required."
            )
        kwargs = {
            "facility": facility.id,
            "start_date": start_date,
            "end_date": end_date,
            "locale": locale,
        }
        return {
            "facility_id": facility.id,
            "kwargs": kwargs,
            "args": [facility.id],
        }


def _exportlogcsv(log_type, facility_id, start_date, end_date, locale):
    call_command(
        "exportlogs",
        log_type=log_type,
        facility=facility_id,
        overwrite=True,
        start_date=start_date,
        end_date=end_date,
        locale=locale,
        use_storage=True,
    )


@register_task(
    validator=ExportLogCSVValidator,
    track_progress=True,
    permission_classes=[IsAdminForJob],
)
def exportsessionlogcsv(facility_id, **kwargs):
    """
    Dumps in csv format the content session logs.

    :param: facility.
    """
    _exportlogcsv(
        "session",
        facility_id,
        kwargs.get("start_date"),
        kwargs.get("end_date"),
        kwargs.get("locale"),
    )


@register_task(
    validator=ExportLogCSVValidator,
    track_progress=True,
    permission_classes=[IsAdminForJob],
)
def exportsummarylogcsv(facility_id, **kwargs):
    """
    Dumps in csv format the content summary logs.

    :param: facility.
    """
    _exportlogcsv(
        "summary",
        facility_id,
        kwargs.get("start_date"),
        kwargs.get("end_date"),
        kwargs.get("locale"),
    )


@register_task(job_id=LOGS_CLEANUP_JOB_ID)
def log_exports_cleanup():
    """
    Cleanup log_exports csv files that does not have
    related record in GenerateCSVLogRequest model
    """
    valid_filenames_set = get_valid_filenames()
    try:
        _, files_in_storage = private_storage.listdir("log_export/")
    except FileNotFoundError:
        return
    # Prefix the filenames with the directory name because that's what we'll
    # get from get_valid_filenames
    for filename in [f"log_export/{filename}" for filename in files_in_storage]:
        if filename not in valid_filenames_set:
            private_storage.delete(filename)
