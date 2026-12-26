import os

import pytest

RELEASE_WORKFLOW = os.path.join(
    os.path.dirname(__file__), "..", ".github", "workflows", "release_kolibri.yml"
)


def test_kolibri_is_promoted_to_the_ppa_after_kolibri_server():
    # PyYAML is only installed with drf-yasg, which is gated to Python 3.8 and later.
    yaml = pytest.importorskip("yaml")
    with open(RELEASE_WORKFLOW, encoding="utf-8") as f:
        jobs = yaml.safe_load(f)["jobs"]
    assert "server_release" in jobs["deb_release_ppa"]["needs"]
