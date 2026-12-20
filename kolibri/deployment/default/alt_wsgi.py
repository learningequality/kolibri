"""
WSGI config for the alternate origin server used for serving
sandboxed content
"""

import os

import django

from kolibri.core.content.sandbox_static import get_sandbox_static_locations
from kolibri.core.content.utils import paths
from kolibri.utils import conf

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE", "kolibri.deployment.default.settings.base"
)


def _not_found_application(environ, start_response):
    start_response(
        "404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "0")]
    )
    return []


def generate_alt_wsgi_application():
    django.setup(set_prefix=False)

    # Defer these imports until after django setup has run, as they depend
    # on Django models (via the NetworkClient) or the plugin registry
    from kolibri.utils.kolibri_whitenoise.dynamic_whitenoise import DynamicWhiteNoise  # noqa: PLC0415

    alt_content_path = "/" + paths.get_content_url(
        paths.zip_content_path_prefix()
    ).lstrip("/")

    content_dirs = [paths.get_content_dir_path(), *paths.get_content_fallback_paths()]

    static_root = paths.zip_content_static_root()

    static_locations = [
        (static_root + prefix, fs_path)
        for prefix, fs_path in get_sandbox_static_locations()
    ]

    # Mount static files
    return DynamicWhiteNoise(
        _not_found_application,
        dynamic_locations=[
            (alt_content_path, content_dir) for content_dir in content_dirs
        ]
        + static_locations,
        zip_content_prefix=paths.get_zip_content_base_path(),
        dynamic_cache_size=conf.OPTIONS["Cache"]["CACHE_MAX_ENTRIES"],
    )


alt_application = generate_alt_wsgi_application()
