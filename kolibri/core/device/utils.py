"""
Do all imports of the device settings model inside the function scope here,
so as to allow these functions to be easily imported without worrying about
circular imports.
"""

import json
import logging
import os
import platform
from functools import lru_cache
from ipaddress import ip_address
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.utils import OperationalError
from django.db.utils import ProgrammingError
from django.http import QueryDict
from django.urls import reverse

import kolibri
from kolibri.core.auth.constants.facility_presets import mappings
from kolibri.core.auth.errors import IncompatibleDeviceSettingError
from kolibri.core.content.constants.schema_versions import MIN_CONTENT_SCHEMA_VERSION
from kolibri.core.device.hooks import CheckIsMeteredHook
from kolibri.utils.android import ANDROID_PLATFORM_SYSTEM_VALUE
from kolibri.utils.android import on_android
from kolibri.utils.conf import OPTIONS
from kolibri.utils.server import get_port
from kolibri.utils.server import get_urls

logger = logging.getLogger(__name__)

LANDING_PAGE_SIGN_IN = "sign-in"
LANDING_PAGE_LEARN = "learn"

APP_KEY_COOKIE_NAME = "app_key_cookie"
APP_AUTH_TOKEN_COOKIE_NAME = "app_auth_token_cookie"

DEVICE_UNUSABLE_NO_SUPERUSERS = "NO_SUPERUSERS"
DEVICE_UNUSABLE_SUPERUSERS_SOFT_DELETED = "SUPERUSERS_SOFT_DELETED"


class DeviceAlreadyProvisioned(Exception):
    pass


no_default_value = object()


def get_device_setting(setting):
    """
    Get a device setting from the database, or return the default value if it is not set or
    the device is not provisioned.
    :param setting: a string key to the model attribute or property
    :return: the value of the setting
    """
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import Facility  # noqa: PLC0415

    # Cycle: device.models imports this module.
    from .models import DeviceSettings  # noqa: PLC0415

    try:
        device_settings = DeviceSettings.objects.get()
    except (
        DeviceSettings.DoesNotExist,
        OperationalError,
        ProgrammingError,
        Facility.DoesNotExist,
    ):
        # create an unsaved model object to leverage the defaults
        device_settings = DeviceSettings()

    return getattr(device_settings, setting)


def device_provisioned():
    return get_device_setting("is_provisioned")


def is_landing_page(landing_page):
    return get_device_setting("landing_page") == landing_page


def allow_guest_access():
    if device_provisioned() and get_device_setting("allow_guest_access"):
        return True

    return is_landing_page(LANDING_PAGE_LEARN)


def allow_learner_unassigned_resource_access():
    if get_device_setting("allow_learner_unassigned_resource_access"):
        return True

    return is_landing_page(LANDING_PAGE_LEARN)


def allow_peer_unlisted_channel_import():
    return get_device_setting("allow_peer_unlisted_channel_import")


def allow_other_browsers_to_connect():
    return get_device_setting("allow_other_browsers_to_connect")


def set_device_settings(**kwargs):
    """
    Set the device settings, even if unprovisioned.
    :param kwargs: a dictionary of key-value pairs to set on the device settings model
    """
    # Cycle: device.models imports this module.
    from .models import DeviceSettings  # noqa: PLC0415

    try:
        device_settings = DeviceSettings.objects.get()
    except DeviceSettings.DoesNotExist:
        device_settings = DeviceSettings(
            # model field's default is a static value, which could change during unit tests
            language_id=settings.LANGUAGE_CODE
        )

    for key, value in kwargs.items():
        setattr(device_settings, key, value)

    device_settings.save()


def provision_device(device_name=None, is_provisioned=True, **kwargs):
    # Cycle: device.models imports this module.
    from .models import DeviceSettings  # noqa: PLC0415

    if is_provisioned and device_provisioned():
        raise DeviceAlreadyProvisioned("Device has already been provisioned.")

    set_device_settings(**kwargs)
    device_settings = DeviceSettings.objects.get()
    if device_name is not None:
        device_settings.name = device_name
    device_settings.is_provisioned = is_provisioned
    device_settings.save()


def provision_single_user_device(user, **kwargs):
    # Cycle: device.models imports this module.
    from .models import DevicePermissions  # noqa: PLC0415

    # if device has not been provisioned, set it up
    if not device_provisioned():
        provision_device(**kwargs)
        set_device_settings(subset_of_users_device=True)

    DevicePermissions.objects.get_or_create(
        user=user, defaults={"is_superuser": False, "can_manage_content": True}
    )


def valid_app_key(app_key):
    # Cycle: device.models imports this module.
    from .models import DeviceAppKey  # noqa: PLC0415

    return app_key == DeviceAppKey.get_app_key()


def valid_app_key_on_request(request):
    return APP_KEY_COOKIE_NAME in request.COOKIES and valid_app_key(
        request.COOKIES.get(APP_KEY_COOKIE_NAME)
    )


def set_app_key_on_response(response, auth_token):
    # Cycle: device.models imports this module.
    from .models import DeviceAppKey  # noqa: PLC0415

    response.set_cookie(APP_KEY_COOKIE_NAME, DeviceAppKey.get_app_key())

    if auth_token:
        response.set_cookie(APP_AUTH_TOKEN_COOKIE_NAME, auth_token, httponly=True)


def _check_setting(name, available, msg):
    if name not in available:
        raise ValueError(msg.format(name))


def check_facility_setting(name):
    AVAILABLE_SETTINGS = [
        "learner_can_edit_username",
        "learner_can_edit_name",
        "learner_can_edit_password",
        "learner_can_sign_up",
        "learner_can_delete_account",
        "learner_can_login_with_no_password",
        "show_download_button_in_learn",
    ]
    _check_setting(
        name,
        AVAILABLE_SETTINGS,
        "'{}' is not a facility setting that can be changed by this command",
    )


def check_device_setting(name):
    AVAILABLE_SETTINGS = [
        "language_id",
        "landing_page",
        "allow_guest_access",
        "allow_peer_unlisted_channel_import",
        "allow_learner_unassigned_resource_access",
        "name",
        "allow_other_browsers_to_connect",
    ]
    _check_setting(
        name,
        AVAILABLE_SETTINGS,
        "'{}' is not a device setting that can be changed by this command",
    )


def _invalid_setting(kind, name, messages):
    return ValueError(f"{kind} setting '{name}' is not valid: {' '.join(messages)}")


def _clean_string(model, field_name, value):
    """
    Check a string as saving the model would. The model field alone would turn
    other types, such as a list, into a string.
    """
    if not isinstance(value, str):
        raise ValidationError("It must be a string.")
    return model._meta.get_field(field_name).clean(value, None)


def validate_facility_name(facility_name):
    """
    Raises ValueError if a facility name, when given, isn't valid.
    """
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import Facility  # noqa: PLC0415

    if facility_name is None:
        return
    try:
        _clean_string(Facility, "name", facility_name)
    except ValidationError as e:
        raise ValueError(
            f"The facility name is not valid: {' '.join(e.messages)}"
        ) from e


def validate_superuser(username, password):
    """
    Raises ValueError if a superuser's username or password, when given, isn't
    valid.
    """
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import FacilityUser  # noqa: PLC0415

    for field_name, value in (("username", username), ("password", password)):
        if value is None or value == "":
            continue
        try:
            _clean_string(FacilityUser, field_name, value)
        except ValidationError as e:
            raise ValueError(
                f"The superuser {field_name} is not valid: {' '.join(e.messages)}"
            ) from e


def validate_facility_settings(new_settings):
    """
    Check facility settings from the command line or a provisioning file as
    the facility settings API does, and return the values to save.
    Raises ValueError, naming the setting, if one isn't valid.
    """
    # Cycle: the viewset imports this module.
    from kolibri.core.auth.viewsets.facility_dataset import FacilityDatasetSerializer  # noqa: PLC0415

    if not isinstance(new_settings, dict):
        raise ValueError("Facility settings must be a JSON object")
    for key in new_settings:
        check_facility_setting(key)

    serializer = FacilityDatasetSerializer(data=new_settings, partial=True)
    if not serializer.is_valid():
        raise _invalid_setting("Facility", *next(iter(serializer.errors.items())))
    return dict(serializer.validated_data)


def _check_extra_setting(name, value):
    """
    Check a setting kept in extra_settings with the model field's validators.
    """
    # Cycle: device.models imports this module.
    from .models import DeviceSettings  # noqa: PLC0415

    extra_settings = {**get_device_setting("extra_settings"), name: value}
    try:
        # One at a time, so that a value of the wrong shape fails the schema
        # check before it reaches validators that expect the right shape.
        for validator in DeviceSettings._meta.get_field("extra_settings").validators:
            validator(extra_settings)
    except ValidationError as e:
        raise _invalid_setting("Device", name, e.messages) from e

    # The schema allows any integer, but the device settings page only
    # allows a limit of 0 or more.
    if name == "limit_for_autodownload" and value < 0:
        raise _invalid_setting("Device", name, ["It can't be negative."])
    return value


def validate_device_settings(new_settings, facility=None, allow_extra_settings=False):
    """
    Check device settings from the command line or a provisioning file as
    the device settings API does, and return the values to save.
    Raises ValueError, naming the setting, if one isn't valid.
    :param allow_extra_settings: whether to accept the settings kept in
    extra_settings, which can't be set when provisioning
    """
    # Cycle: device.models imports this module.
    from .models import DeviceSettings  # noqa: PLC0415
    from .models import extra_settings_schema  # noqa: PLC0415

    # Cycle: the viewset imports device.models, which imports this module.
    from .viewsets.device_settings import DeviceSettingsSerializer  # noqa: PLC0415

    if not isinstance(new_settings, dict):
        raise ValueError("Device settings must be a JSON object")

    # The serializer has no fields for the settings kept in extra_settings or
    # for the device name, so check those as saving the model would.
    settings_to_set = {}
    for key, value in new_settings.items():
        if allow_extra_settings and key in extra_settings_schema["properties"]:
            settings_to_set[key] = _check_extra_setting(key, value)
        else:
            check_device_setting(key)

    serializer = DeviceSettingsSerializer(data=new_settings, partial=True)
    if not serializer.is_valid():
        raise _invalid_setting("Device", *next(iter(serializer.errors.items())))
    settings_to_set.update(serializer.validated_data)

    if "name" in new_settings:
        try:
            settings_to_set["name"] = _clean_string(
                DeviceSettings, "name", new_settings["name"]
            )
        except ValidationError as e:
            raise _invalid_setting("Device", "name", e.messages) from e

    if facility is not None:
        settings_to_set["default_facility"] = facility

    return settings_to_set


def create_facility(facility_name=None, preset=None):
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import Facility  # noqa: PLC0415

    facility = Facility.objects.create(name=facility_name)
    logger.info("Facility with name '%s' created.", facility.name)

    # Only set preset data if we have created the facility, otherwise leave previous data intact
    if preset:
        dataset_data = mappings[preset]
        facility.dataset.preset = preset
        for key, value in dataset_data.items():
            setattr(facility.dataset, key, value)
        facility.dataset.save()
        logger.info("Facility preset changed to %s.", preset)
    return facility


def _create_superuser(username, password, facility):
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import FacilityUser  # noqa: PLC0415

    if FacilityUser.objects.is_username_taken(username, facility):
        logger.warning(
            "An account with username '%s' already exists in facility '%s', not creating user account.",
            username,
            facility,
        )
        return
    FacilityUser.objects.create_superuser(username, password, facility=facility)
    logger.info(
        "Superuser created with username '%s' in facility '%s'.",
        username,
        facility,
    )


def setup_device_and_facility(
    facility,
    facility_name,
    preset,
    facility_settings,
    device_settings,
    username,
    password,
):
    # Cycle: device.models imports this module.
    from .models import clear_device_settings_cache  # noqa: PLC0415

    try:
        with transaction.atomic():
            if facility is None and facility_name is not None:
                facility = create_facility(
                    facility_name=facility_name,
                    preset=preset,
                )

                if facility_settings:
                    for key, value in facility_settings.items():
                        setattr(facility.dataset, key, value)
                    facility.dataset.save()
                    logger.info("Facility settings updated with %s", facility_settings)

            provision_device(**device_settings)
            logger.info("Device settings updated with %s", device_settings)

            if username and password and facility:
                _create_superuser(username, password, facility)
    finally:
        # Saving the device settings caches them, and a rollback doesn't undo
        # that, so the device would still look provisioned.
        clear_device_settings_cache()


def get_facility_by_name(facility_name):
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import Facility  # noqa: PLC0415

    facility = None

    if facility_name:
        facility_query = Facility.objects.filter(name__iexact=facility_name)

        if facility_query.exists():
            facility = facility_query.get()
            logger.warning(
                "Facility with name '%s' already exists, not modifying preset.",
                facility.name,
            )
    else:
        facility = Facility.get_default_facility() or Facility.objects.first()

    return facility


def remove_provisioning_file(file_path):
    try:
        os.unlink(file_path)
        logger.info(
            "Removed automatic provisioning file %s after successful provisioning",
            file_path,
        )
    except OSError:
        logger.warning(
            "Unable to remove provisioning file %s after successful provisioning",
            file_path,
        )


def _read_provisioning_file(file_path):
    if not os.path.exists(file_path):
        raise ValidationError(f"File {file_path} does not exist")

    try:
        with open(file_path, encoding="utf-8-sig") as f:
            options = json.load(f)
    except OSError as e:
        raise ValidationError(f"File {file_path} could not be opened") from e
    except ValueError as e:
        raise ValidationError(f"File {file_path} did not contain valid JSON") from e

    if not isinstance(options, dict):
        raise ValidationError(f"File {file_path} did not contain a JSON object")
    return options


def _validate_provisioning_options(options):
    """
    Check the contents of a provisioning file, and return the facility and
    device settings to save.
    Raises ValueError, naming what isn't valid.
    """
    validate_facility_name(options.get("facility_name"))

    preset = options.get("preset")
    if preset is not None and preset not in mappings:
        raise ValueError(f"The preset '{preset}' is not one of {', '.join(mappings)}")

    superuser = options.get("superuser", {})
    if not isinstance(superuser, dict):
        raise ValueError("The superuser must be a JSON object")
    validate_superuser(superuser.get("username"), superuser.get("password"))

    return (
        validate_facility_settings(options.get("facility_settings", {})),
        validate_device_settings(options.get("device_settings", {})),
    )


def provision_from_file(file_path):
    """
    Expects a JSON file with the following format (example values supplied):
    {
        "facility_name": "My Facility",
        "preset": "formal",
        "facility_settings": {
            "learner_can_edit_username": true,
            "learner_can_edit_name": true,
            "learner_can_edit_password": false,
            "learner_can_sign_up": true,
            "learner_can_delete_account": true,
            "learner_can_login_with_no_password": true,
            "show_download_button_in_learn": true
        },
        "device_settings": {
            "language_id": "en",
            "landing_page": "learn",
            "allow_guest_access": true,
            "allow_peer_unlisted_channel_import": true,
            "allow_learner_unassigned_resource_access": true,
            "name": "My Device",
            "allow_other_browsers_to_connect": true
        },
        "superuser": {
            "username": "superuser",
            "password": "password"
        }
    }
    All fields are optional.
    """
    if device_provisioned():
        raise ValidationError("Device is already provisioned")

    options = _read_provisioning_file(file_path)

    try:
        facility_settings, device_settings = _validate_provisioning_options(options)
    except ValueError as e:
        raise ValidationError(f"Invalid provisioning file {file_path}: {e}") from e

    facility_name = options.get("facility_name")
    superuser = options.get("superuser", {})

    try:
        setup_device_and_facility(
            get_facility_by_name(facility_name),
            facility_name,
            options.get("preset"),
            facility_settings,
            device_settings,
            superuser.get("username"),
            superuser.get("password"),
        )
    except IncompatibleDeviceSettingError as e:
        raise ValidationError(f"Invalid provisioning file {file_path}: {e}") from e

    remove_provisioning_file(file_path)


device_info_keys = {
    "1": [
        "application",
        "kolibri_version",
        "instance_id",
        "device_name",
        "operating_system",
    ],
    "2": [
        "application",
        "kolibri_version",
        "instance_id",
        "device_name",
        "operating_system",
        "subset_of_users_device",
    ],
    "3": [
        "application",
        "kolibri_version",
        "instance_id",
        "device_name",
        "operating_system",
        "subset_of_users_device",
        "min_content_schema_version",
    ],
}

DEVICE_INFO_VERSION = "3"


def get_device_info(version=DEVICE_INFO_VERSION):
    """
    Returns metadata information about the device
    The default kwarg version should always be the latest
    version of device info that this function supports.
    We maintain historic versions for backwards compatibility
    """

    if version not in device_info_keys:
        version = DEVICE_INFO_VERSION

    # kolibri.utils.main imports this module before Django setup.
    from morango.models import InstanceIDModel  # noqa: PLC0415

    instance_model = InstanceIDModel.get_or_create_current_instance()[0]
    if device_provisioned():
        device_name = get_device_setting("name")
        subset_of_users_device = get_device_setting("subset_of_users_device")
    else:
        device_name = instance_model.hostname
        subset_of_users_device = False

    all_info = {
        "application": "kolibri",
        "kolibri_version": kolibri.__version__,
        "instance_id": instance_model.id,
        "device_name": device_name,
        "operating_system": ANDROID_PLATFORM_SYSTEM_VALUE
        if on_android()
        else platform.system(),
        "subset_of_users_device": subset_of_users_device,
        "min_content_schema_version": MIN_CONTENT_SCHEMA_VERSION,
    }

    info = {}

    # By this point, we have validated that the version is in device_info_keys
    for key in device_info_keys.get(version, []):
        info[key] = all_info[key]

    return info


@lru_cache()
def is_full_facility_import(dataset_id):
    """
    Returns True if this the dataset_id holds a facility that has been fully imported.
    """
    # kolibri.utils.main imports this module before Django setup.
    from morango.models.certificates import Certificate  # noqa: PLC0415

    # Cycle: this pulls in kolibri.utils.conf, which loads plugins that import this module.
    from kolibri.core.auth.constants.morango_sync import ScopeDefinitions  # noqa: PLC0415

    return (
        Certificate.objects.get(id=dataset_id)
        .get_descendants(include_self=True)
        .exclude(_private_key__isnull=True)
        .filter(scope_definition_id=ScopeDefinitions.FULL_FACILITY)
        .exists()
    )


def get_device_unusable_reason():
    # Cycle: auth.models imports this module.
    from kolibri.core.auth.models import FacilityUser  # noqa: PLC0415

    is_soud = get_device_setting("subset_of_users_device")
    if not is_soud:
        return None

    superadmins = FacilityUser.all_objects.filter(devicepermissions__is_superuser=True)
    if not superadmins.exists():
        return DEVICE_UNUSABLE_NO_SUPERUSERS

    non_soft_deleted_superadmins = FacilityUser.objects.filter(
        devicepermissions__is_superuser=True
    )
    if not non_soft_deleted_superadmins.exists():
        return DEVICE_UNUSABLE_SUPERUSERS_SOFT_DELETED
    return None


def using_metered_connection():
    """
    :return: a boolean indicating whether the device is using a metered connection
    """
    try:
        return CheckIsMeteredHook.execute_is_metered_check()
    except NotImplementedError:
        return False


def app_initialize_url(next_url=None, auth_token=None):
    # Cycle: device.models imports this module.
    from kolibri.core.device.models import DeviceAppKey  # noqa: PLC0415

    url = reverse(
        "kolibri:core:initialize_app",
        args=(DeviceAppKey.get_app_key(),),
    )
    query_dict = QueryDict(mutable=True)

    if auth_token is not None:
        query_dict["auth_token"] = auth_token

    if next_url is not None:
        query_dict["next"] = next_url
    query_string = query_dict.urlencode()
    return url + ("?" + query_string if query_string else "")


def is_loopback_url(url):
    hostname = urlparse(url).hostname
    if hostname == "localhost":
        return True
    try:
        return ip_address(hostname).is_loopback
    except ValueError:
        return False


def get_request_url(request):
    return request.build_absolute_uri(
        "/" + OPTIONS["Deployment"]["URL_PATH_PREFIX"].lstrip("/")
    )


def get_server_urls(request):
    _status, urls = get_urls(listen_port=get_port())
    if urls:
        return urls
    # Will not return anything when running the debug server, so at least return the current URL
    return [get_request_url(request)]
