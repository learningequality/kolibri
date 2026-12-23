# /// script
# requires-python = ">=3.10"
# dependencies = ["requests==2.27.1"]
# ///
"""
This module defines a function for customizing the requirements used at Kolibri build time
and hence bundled into the dist folder.

For more detail see the documentation in __init__.py
"""

import logging
import os
import tempfile

import requests

logger = logging.getLogger(__name__)


def add_requirements_to_base():
    if os.environ.get("EXTRA_REQUIREMENTS"):
        file_path = os.environ["EXTRA_REQUIREMENTS"]
        # We have been passed a URL, not a local file path
        if file_path.startswith("http"):
            logger.info("Downloading extra requirements from %s", file_path)
            _, path = tempfile.mkstemp(suffix=".txt", text=True)
            with open(path, "w", encoding="utf-8") as f:
                r = requests.get(file_path)
                f.write(r.content)
            file_path = path
        try:
            with open(file_path, encoding="utf-8") as f:
                requirements = [
                    requirement.strip()
                    for requirement in f.readlines()
                    if requirement.strip()
                ]
            if requirements:
                with open(
                    os.path.join(os.path.dirname(__file__), "../requirements.txt"),
                    "a",
                    encoding="utf-8",
                ) as f:
                    f.writelines(requirements)
        except OSError:
            pass


if __name__ == "__main__":
    add_requirements_to_base()
