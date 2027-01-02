from django.utils.translation import gettext_lazy as _

# Error messages ###
# TODO: Consolidate with error constants and messages in kolibri/core/auth/utils/bulk_import.py
NO_FACILITY = 7
FILE_WRITE_ERROR = 9

MESSAGES = {
    NO_FACILITY: _(
        "No default facility exists. Make sure to set up a facility on the device before running this command"
    ),
    FILE_WRITE_ERROR: _("Error trying to write csv file"),
}
