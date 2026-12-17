#!/usr/bin/env python
"""
Thin compatibility shim for tools that expect setup.py (e.g. python-for-android).
All configuration is in pyproject.toml.
"""

import ast

from setuptools import setup

try:
    import setuptools_scm  # noqa: F401
except ImportError:
    with open("kolibri/_version.py", encoding="utf-8") as version_file:
        version = ast.literal_eval(version_file.read().rsplit("=", 1)[1].strip())
    setup(version=version)
else:
    setup()
