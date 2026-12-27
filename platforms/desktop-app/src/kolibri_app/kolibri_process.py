"""Unified Kolibri Process Implementation

This module provides a unified KolibriProcess class that directly inherits from
KolibriProcessBus, consolidating initialization logic that was previously duplicated
across platform-specific implementations.

Platform-specific behavior is achieved by adding different plugins to the same
base process class, rather than having separate wrapper classes per platform.
"""

from kolibri.main import enable_plugin
from kolibri.main import initialize
from kolibri.utils.server import KolibriProcessBus
from kolibri_app.logger import logging


class KolibriProcess(KolibriProcessBus):
    """
    Unified Kolibri server process that directly inherits from KolibriProcessBus.

    This class consolidates the initialization logic previously duplicated across
    Windows and POSIX implementations, reducing code duplication and providing
    a single source of truth for Kolibri server setup.

    Platform-specific behavior is achieved by adding different plugins after
    construction, rather than through inheritance or wrapper classes.
    """

    def __init__(self, port=None, zip_port=None):
        logging.info("Initializing Kolibri...")
        enable_plugin("kolibri_app")
        initialize()

        # morango.models defines Django models, which need the settings and app
        # registry that initialize() sets up.
        from morango.models.fields.crypto import Key  # noqa: PLC0415

        logging.info(f"Morango key backend: {Key.__name__}")

        super().__init__(port=port, zip_port=zip_port)

        logging.info(f"KolibriProcess initialized on port {self.port}")
