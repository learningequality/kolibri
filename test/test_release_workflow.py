import os

import yaml

RELEASE_WORKFLOW = os.path.join(
    os.path.dirname(__file__), "..", ".github", "workflows", "release_kolibri.yml"
)


def test_kolibri_is_promoted_to_the_ppa_after_kolibri_server():
    with open(RELEASE_WORKFLOW, encoding="utf-8") as f:
        jobs = yaml.safe_load(f)["jobs"]
    assert "server_release" in jobs["deb_release_ppa"]["needs"]
