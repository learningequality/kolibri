from kolibri.deployment.default.settings.base import get_zip_content_csp_sources


def test_zip_content_csp_sources_port():
    assert get_zip_content_csp_sources(8081) == ("*:8081",)


def test_zip_content_csp_sources_origin():
    assert get_zip_content_csp_sources("https://zip.example.com") == (
        "https://zip.example.com",
    )


def test_zip_content_csp_sources_blank():
    assert get_zip_content_csp_sources("") == ("http:", "https:")
    assert get_zip_content_csp_sources(None) == ("http:", "https:")
