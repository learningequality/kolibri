"""
Django settings for kolibri project.

For more information on this file, see
https://docs.djangoproject.com/en/3.2/topics/settings/

For the full list of settings and their values, see
https://docs.djangoproject.com/en/3.2/ref/settings/
"""

import os
import sys
from urllib.parse import urljoin

import pytz
from django.conf import locale
from morango.constants import settings as morango_settings
from tzlocal import get_localzone_name
from tzlocal.utils import ZoneInfoNotFoundError

import kolibri
from kolibri.deployment.default.cache import CACHES
from kolibri.deployment.default.sqlite_db_names import ADDITIONAL_SQLITE_DATABASES
from kolibri.deployment.default.sqlite_db_names import get_sqlite_database_path
from kolibri.deployment.default.sqlite_db_names import JOB_STORAGE
from kolibri.plugins.utils.settings import apply_settings
from kolibri.utils import conf
from kolibri.utils import i18n
from kolibri.utils.logger import get_logging_config

try:
    isolation_level = None
    import psycopg2

    isolation_level = psycopg2.extensions.ISOLATION_LEVEL_SERIALIZABLE
except ImportError:
    pass


def _get_postgres_ssl_options(database_options):
    ssl_mode = database_options["DATABASE_SSL_MODE"]
    if ssl_mode == "disable":
        return {}

    ssl_options = {"sslmode": ssl_mode}
    ssl_root_cert = database_options["DATABASE_SSL_ROOT_CERT"].strip()
    if ssl_root_cert:
        ssl_options["sslrootcert"] = ssl_root_cert
    return ssl_options


# ~608 days: the effectively-unlimited session length used when AUTO_LOGOUT_TIME
# is 0 (e.g. the single-user app installers).
UNLIMITED_SESSION_COOKIE_AGE = 52560000


def _get_session_cookie_age(auto_logout_time):
    return auto_logout_time or UNLIMITED_SESSION_COOKIE_AGE


if not os.path.exists(conf.KOLIBRI_HOME):
    raise RuntimeError("The KOLIBRI_HOME dir does not exist")

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
# import kolibri, so we can get the path to the module.
# we load other utilities related to i18n
# This is essential! We load the kolibri conf INSIDE the Django conf

KOLIBRI_MODULE_PATH = os.path.dirname(kolibri.__file__)

BASE_DIR = os.path.abspath(os.path.dirname(__name__))

LOCALE_PATHS = [os.path.join(KOLIBRI_MODULE_PATH, "locale")]

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/3.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = "f@ey3)y^03r9^@mou97apom*+c1m#b1!cwbm50^s4yk72xce27"

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = conf.OPTIONS["Server"]["DEBUG"]

ALLOWED_HOSTS = ["*"]

# Application definition

INSTALLED_APPS = [
    "kolibri.core",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_filters",
    "kolibri.core.auth.apps.KolibriAuthConfig",
    "kolibri.core.bookmarks",
    "kolibri.core.content",
    "kolibri.core.logger",
    "kolibri.core.notifications.apps.KolibriNotificationsConfig",
    "kolibri.core.tasks.apps.KolibriTasksConfig",
    "kolibri.core.deviceadmin",
    "kolibri.core.webpack",
    "kolibri.core.exams",
    "kolibri.core.courses",
    "kolibri.core.device",
    "kolibri.core.discovery",
    "kolibri.core.lessons",
    "kolibri.core.analytics",
    "kolibri.core.attendance",
    "rest_framework",
    "django_js_reverse",
    "jsonfield",
    "morango",
]

MIDDLEWARE = [
    "kolibri.core.analytics.middleware.cherrypy_access_log_middleware",
    "kolibri.core.device.middleware.ProvisioningErrorHandler",
    "kolibri.core.device.middleware.DatabaseBusyErrorHandler",
    "django.middleware.cache.UpdateCacheMiddleware",
    "kolibri.core.analytics.middleware.MetricsMiddleware",
    "kolibri.core.auth.middleware.KolibriSessionMiddleware",
    "kolibri.core.device.middleware.KolibriLocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "csp.middleware.CSPMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "kolibri.core.auth.middleware.CustomAuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.cache.FetchFromCacheMiddleware",
]

# By default don't cache anything unless it explicitly requests it to!
CACHE_MIDDLEWARE_SECONDS = 0

CACHE_MIDDLEWARE_KEY_PREFIX = "pages"

CACHES = CACHES

ROOT_URLCONF = "kolibri.deployment.default.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "kolibri.core.context_processors.custom_context_processor.developer_mode",
            ]
        },
    }
]

WSGI_APPLICATION = "kolibri.deployment.default.wsgi.application"


# Database
# https://docs.djangoproject.com/en/3.2/ref/settings/#databases

if conf.OPTIONS["Database"]["DATABASE_ENGINE"] == "sqlite":
    # SQLite only loads planner statistics when a connection reads the schema,
    # and ANALYZE doesn't change the schema, so recycle request-thread connections
    # daily to pick up the nightly statistics refresh.
    sqlite_conn_max_age = 24 * 60 * 60
    # Using custom SQLite backend that uses BEGIN IMMEDIATE transactions.
    # Once upgraded to Django 5.2+, revert to "django.db.backends.sqlite3" and use
    # the transaction_mode option instead.
    DATABASES = {
        "default": {
            "ENGINE": "kolibri.deployment.default.db.backends.sqlite3",
            "NAME": get_sqlite_database_path("default"),
            "OPTIONS": {"timeout": 100},
            "CONN_MAX_AGE": sqlite_conn_max_age,
        }
    }

    for additional_db in ADDITIONAL_SQLITE_DATABASES:
        db_config = {
            "ENGINE": "kolibri.deployment.default.db.backends.sqlite3",
            "NAME": get_sqlite_database_path(additional_db),
            "OPTIONS": {"timeout": 100},
            "CONN_MAX_AGE": sqlite_conn_max_age,
        }

        if additional_db == JOB_STORAGE:
            # Override test config for job storage to use a sqlite file in KOLIBRI_HOME rather than in-memory
            # as jobs tasks may be run in a separate thread/process
            db_config["TEST"] = {
                "NAME": os.path.join(conf.KOLIBRI_HOME, "test_job_storage.sqlite3")
            }

        DATABASES[additional_db] = db_config

    DATABASE_ROUTERS = (
        "kolibri.core.auth.models.SessionRouter",
        "kolibri.core.notifications.models.NotificationsRouter",
        "kolibri.core.device.models.SyncQueueRouter",
        "kolibri.core.discovery.models.NetworkLocationRouter",
        "kolibri.core.tasks.models.KolibriTasksRouter",
    )

elif conf.OPTIONS["Database"]["DATABASE_ENGINE"] == "postgres":
    postgres_ssl_options = _get_postgres_ssl_options(conf.OPTIONS["Database"])

    default_db_options = {}
    if postgres_ssl_options:
        default_db_options["OPTIONS"] = postgres_ssl_options.copy()

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": conf.OPTIONS["Database"]["DATABASE_NAME"],
            "PASSWORD": conf.OPTIONS["Database"]["DATABASE_PASSWORD"],
            "USER": conf.OPTIONS["Database"]["DATABASE_USER"],
            "HOST": conf.OPTIONS["Database"]["DATABASE_HOST"],
            "PORT": conf.OPTIONS["Database"]["DATABASE_PORT"],
            "TEST": {"NAME": "test"},
            **default_db_options,
        },
        "default-serializable": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": conf.OPTIONS["Database"]["DATABASE_NAME"],
            "PASSWORD": conf.OPTIONS["Database"]["DATABASE_PASSWORD"],
            "USER": conf.OPTIONS["Database"]["DATABASE_USER"],
            "HOST": conf.OPTIONS["Database"]["DATABASE_HOST"],
            "PORT": conf.OPTIONS["Database"]["DATABASE_PORT"],
            "OPTIONS": {
                "isolation_level": isolation_level,
                **postgres_ssl_options,
            },
            "TEST": {"MIRROR": "default"},
        },
    }

DEFAULT_AUTO_FIELD = "django.db.models.AutoField"


PRIVATE_FILE_STORAGE = {
    "BACKEND": "django.core.files.storage.FileSystemStorage",
    "OPTIONS": {"location": os.path.join(conf.KOLIBRI_HOME, "private_files")},
}

if conf.OPTIONS["FileStorage"]["STORAGE_BACKEND"] == "gcs":
    DEFAULT_FILE_STORAGE = "storages.backends.gcloud.GoogleCloudStorage"
    GS_BUCKET_NAME = conf.OPTIONS["FileStorage"]["GS_BUCKET_NAME"]
    GS_PROJECT_ID = conf.OPTIONS["FileStorage"]["GS_PROJECT_ID"]
    GS_DEFAULT_ACL = conf.OPTIONS["FileStorage"]["GS_DEFAULT_ACL"] or "publicRead"
    PRIVATE_FILE_STORAGE = {
        "BACKEND": "storages.backends.gcloud.GoogleCloudStorage",
        "OPTIONS": {"location": "private_files", "default_acl": "private"},
    }

# Internationalization
# https://docs.djangoproject.com/en/3.2/topics/i18n/

# For language names, see:
# https://en.wikipedia.org/wiki/List_of_ISO_639-1_codes
# http://helpsharepointvision.nevron.com/Culture_Table.html

# django-specific format, e.g.: [ ('bn-bd', 'বাংলা'), ('en', 'English'), ...]
LANGUAGES = [
    (
        i18n.KOLIBRI_LANGUAGE_INFO[lang_code]["intl_code"],
        i18n.KOLIBRI_LANGUAGE_INFO[lang_code]["language_name"],
    )
    for lang_code in conf.OPTIONS["Deployment"]["LANGUAGES"]
    if lang_code in i18n.KOLIBRI_LANGUAGE_INFO
]

# Some languages are not supported out-of-the-box by Django
# Here, we use the language code in Intl.js
EXTRA_LANG_INFO = {
    "ff-cm": {
        "bidi": False,
        "code": "ff-cm",
        "name": "Fulfulde (Cameroon)",
        "name_local": "Fulfulde Mbororoore",
    },
    "el": {
        "bidi": False,
        "code": "el",
        "name": "Greek",
        "name_local": "Ελληνικά",
    },
    "es-419": {
        "bidi": False,
        "code": "es-419",
        "name": "Spanish (Latin America)",
        "name_local": "Español",
    },
    "es-es": {
        "bidi": False,
        "code": "es-es",
        "name": "Spanish (Spain)",
        "name_local": "Español (España)",
    },
    "fr-ht": {
        "bidi": False,
        "code": "fr-ht",
        "name": "Haitian Creole",
        "name_local": "Kreyòl ayisyen",
    },
    "gu-in": {
        "bidi": False,
        "code": "gu-in",
        "name": "Gujarati",
        "name_local": "ગુજરાતી",
    },
    "ha": {
        "bidi": False,
        "code": "ha",
        "name": "Hausa",
        "name_local": "Hausa",
    },
    "ht": {
        "bidi": False,
        "code": "ht",
        "name": "Haitian Creole",
        "name_local": "Kreyòl Ayisyen",
    },
    "id": {
        "bidi": False,
        "code": "id",
        "name": "Indonesian",
        "name_local": "Bahasa Indonesia",
    },
    "ka": {
        "bidi": False,
        "code": "ka",
        "name": "Georgian",
        "name_local": "ქართული",
    },
    "km": {"bidi": False, "code": "km", "name": "Khmer", "name_local": "ភាសាខ្មែរ"},
    "ny": {
        "bidi": False,
        "code": "ny",
        "name": "Chichewa, Chewa, Nyanja",
        "name_local": "Chinyanja",
    },
    "pt-mz": {
        "bidi": False,
        "code": "pt-mz",
        "name": "Portuguese (Mozambique)",
        "name_local": "Português (Moçambique)",
    },
    "uk": {
        "bidi": False,
        "code": "uk",
        "name": "Ukrainian",
        "name_local": "Украї́нська мо́ва",
    },
    "zh": {
        "bidi": False,
        "code": "zh-hans",
        "name": "Simplified Chinese",
        "name_local": "简体中文",
    },
    "yo": {"bidi": False, "code": "yo", "name": "Yoruba", "name_local": "Yorùbá"},
    "zu": {"bidi": False, "code": "zu", "name": "Zulu", "name_local": "isiZulu"},
}
locale.LANG_INFO.update(EXTRA_LANG_INFO)

LANGUAGE_CODE = i18n.get_default_language(
    conf.OPTIONS["Deployment"]["DEFAULT_LANGUAGE"],
    conf.OPTIONS["Deployment"]["LANGUAGES"],
)

try:
    TIME_ZONE = get_localzone_name()
except (pytz.UnknownTimeZoneError, ValueError, ZoneInfoNotFoundError):
    # Do not fail at this point because a timezone was not
    # detected.
    TIME_ZONE = pytz.utc.zone

# Fixes https://github.com/regebro/tzlocal/issues/44
# tzlocal 1.4 returns 'local' if unable to detect the timezone,
# and this TZ id is invalid. get_localzone_name() also returns None
# in containers where /etc/localtime is a plain bind-mounted file with
# no TZ env or /etc/timezone.
if TIME_ZONE is None or TIME_ZONE == "local":
    TIME_ZONE = pytz.utc.zone

USE_I18N = True

USE_L10N = True

USE_TZ = True

# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/3.2/howto/static-files/

path_prefix = conf.OPTIONS["Deployment"]["URL_PATH_PREFIX"]

if path_prefix != "/":
    path_prefix = "/" + path_prefix

STATIC_URL = urljoin(path_prefix, "static/")
STATIC_ROOT = os.path.join(conf.KOLIBRI_HOME, "static")
MEDIA_URL = urljoin(path_prefix, "media/")
MEDIA_ROOT = os.path.join(conf.KOLIBRI_HOME, "media")

FILE_UPLOAD_HANDLERS = [
    "django.core.files.uploadhandler.TemporaryFileUploadHandler",
]

# https://docs.djangoproject.com/en/3.2/ref/settings/#csrf-cookie-path
# Ensure that our CSRF cookie does not collide with other CSRF cookies
# set by other Django apps served from the same domain.
CSRF_COOKIE_PATH = path_prefix
CSRF_COOKIE_NAME = "kolibri_csrftoken"

# https://docs.djangoproject.com/en/3.2/ref/settings/#session-cookie-path
# Ensure that our session cookie does not collidge with other session cookies
# set by other Django apps served from the same domain.
SESSION_COOKIE_PATH = path_prefix

# https://docs.djangoproject.com/en/3.2/ref/settings/#std:setting-LOGGING
# https://docs.djangoproject.com/en/3.2/topics/logging/

LOGGING = get_logging_config(
    conf.LOG_ROOT,
    debug=DEBUG,
    debug_database=conf.OPTIONS["Server"]["DEBUG_LOG_DATABASE"],
)


# Customizing Django auth system
# https://docs.djangoproject.com/en/3.2/topics/auth/customizing/

AUTH_USER_MODEL = "kolibriauth.FacilityUser"

# Our own custom setting to override the anonymous user model

AUTH_ANONYMOUS_USER_MODEL = "kolibriauth.KolibriAnonymousUser"

AUTHENTICATION_BACKENDS = ["kolibri.core.auth.backends.FacilityUserBackend"]


# Django REST Framework
# http://www.django-rest-framework.org/api-guide/settings/

REST_FRAMEWORK = {
    "UNAUTHENTICATED_USER": "kolibri.core.auth.models.KolibriAnonymousUser",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication"
    ],
    "DEFAULT_CONTENT_NEGOTIATION_CLASS": "kolibri.core.negotiation.LimitContentNegotiation",
    "EXCEPTION_HANDLER": "kolibri.core.utils.exception_handler.custom_exception_handler",
}

# System warnings to disable
# see https://docs.djangoproject.com/en/3.2/ref/settings/#silenced-system-checks
# and https://docs.djangoproject.com/en/3.2/ref/checks/#auth
SILENCED_SYSTEM_CHECKS = ["auth.W004"]

# Session configuration

SESSION_ENGINE = "kolibri.core.auth.backends"

SECURE_CONTENT_TYPE_NOSNIFF = True

SESSION_COOKIE_NAME = "kolibri"

SESSION_EXPIRE_AT_BROWSER_CLOSE = False

SESSION_COOKIE_AGE = _get_session_cookie_age(
    conf.OPTIONS["Deployment"]["AUTO_LOGOUT_TIME"]
)

apply_settings(sys.modules[__name__])

MORANGO_INSTANCE_INFO = os.environ.get(
    "MORANGO_INSTANCE_INFO",
    "kolibri.core.auth.constants.morango_sync:CUSTOM_INSTANCE_INFO",
)
# prepend our own Morango Operation to handle custom behaviors during sync
SYNC_OPERATIONS = ("kolibri.core.auth.sync_operations:KolibriSyncOperations",)
MORANGO_INITIALIZE_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_INITIALIZE_OPERATIONS
)
MORANGO_SERIALIZE_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_SERIALIZE_OPERATIONS
)
MORANGO_QUEUE_OPERATIONS = SYNC_OPERATIONS + morango_settings.MORANGO_QUEUE_OPERATIONS
MORANGO_TRANSFERRING_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_TRANSFERRING_OPERATIONS
)
MORANGO_DEQUEUE_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_DEQUEUE_OPERATIONS
)
MORANGO_DESERIALIZE_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_DESERIALIZE_OPERATIONS
)
MORANGO_CLEANUP_OPERATIONS = (
    SYNC_OPERATIONS + morango_settings.MORANGO_CLEANUP_OPERATIONS
)

# whether Kolibri is running within tests
TESTING = False


# Content Security Policy header settings
# https://django-csp.readthedocs.io/en/latest/configuration.html
CSP_DEFAULT_SRC = (
    "'self'",
    "data:",
    "blob:",
    *conf.OPTIONS["Deployment"]["CSP_HOST_SOURCES"],
)

# Use a stricter script source policy to prevent data: from being used
# we still allow blob: as a source for scripts, as this is used for
# processing graphie scripts in Perseus.
CSP_SCRIPT_SRC = (
    "'self'",
    "blob:",
    *conf.OPTIONS["Deployment"]["CSP_HOST_SOURCES"],
)

# Allow inline styles, as we rely on them heavily in our templates
# and the Aphrodite CSS in JS library generates inline styles
CSP_STYLE_SRC = (*CSP_DEFAULT_SRC, "'unsafe-inline'")


def get_zip_content_csp_sources(zip_content_origin, zip_content_port=None):
    """
    Return CSP source tuple for the configured ZIP_CONTENT_ORIGIN and ZIP_CONTENT_PORT options.
    """
    if type(zip_content_origin) is int:
        # A port means the zipcontent host is whichever host the browser used.
        return (f"*:{zip_content_origin}",)
    if zip_content_origin:
        # An explicit origin has been specified, just allow that as the iframe source.
        return (zip_content_origin,)
    if zip_content_port:
        # A port means the zipcontent host is whichever host the browser used.
        return (f"*:{zip_content_port}",)
    # Otherwise, we allow any http origin to be the iframe source.
    # Because 'self:<port>' is not a valid CSP source value.
    return ("http:", "https:")


# Explicitly allow iframe embedding from the our zipcontent origin
# This is necessary for the zipcontent app to work
frame_src = get_zip_content_csp_sources(
    conf.OPTIONS["Deployment"]["ZIP_CONTENT_ORIGIN"],
    conf.OPTIONS["Deployment"]["ZIP_CONTENT_PORT"],
)

# Always allow 'self' and 'data' sources to allow for the kind of
# iframe manipulation needed for epub.js.
CSP_FRAME_SRC = CSP_DEFAULT_SRC + frame_src

# Allow media from our zipcontent origin as well
CSP_MEDIA_SRC = CSP_DEFAULT_SRC + frame_src
