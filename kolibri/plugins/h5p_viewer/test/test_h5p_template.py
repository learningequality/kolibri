import json
import os
import re

from django.test import SimpleTestCase

from kolibri.utils.kolibri_whitenoise.html_injection import (
    INITIALIZE_SANDBOX_FROM_IFRAME,
)

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BUILD_DIR = os.path.join(PLUGIN_DIR, "h5p_build")

TEMPLATE = os.path.join(BUILD_DIR, "h5p.html")

BUILD_MANIFEST = os.path.join(BUILD_DIR, "h5p_build.json")

STATIC_DIR = os.path.join(PLUGIN_DIR, "static", "h5p")


def built_page_name():
    with open(BUILD_MANIFEST, encoding="utf-8") as f:
        return json.load(f)["filename"]


def read_built_page():
    with open(os.path.join(STATIC_DIR, built_page_name()), encoding="utf-8") as f:
        return f.read()


def read_built_assets(pattern):
    contents = []
    for asset in set(re.findall(pattern, read_built_page())):
        with open(os.path.join(STATIC_DIR, asset), encoding="utf-8") as f:
            contents.append(f.read())
    return "".join(contents)


def read_built_css():
    return read_built_assets(r'<link href="([^"]+\.css)"')


def read_built_js():
    return read_built_assets(r'<script defer="defer" src="([^"]+)"')


def read_static_files():
    return {
        os.path.relpath(os.path.join(folder, name), STATIC_DIR)
        for folder, _, names in os.walk(STATIC_DIR)
        for name in names
    }


def css_urls(css):
    return {
        url
        for url in re.findall(r"url\(['\"]?([^)'\"#]+)", css)
        if not url.startswith("data:")
    }


def last_rule(css, selector):
    return re.findall(rf"(?:^|\}}){re.escape(selector)}\{{([^}}]*)", css)[-1]


class H5PTemplateTestCase(SimpleTestCase):
    def test_template_bootstraps_the_sandbox(self):
        """
        The H5P host page is served from the sandbox origin rather than as a
        zipcontent entry, so nothing injects the script for it at request time.
        """
        with open(TEMPLATE, encoding="utf-8") as f:
            self.assertIn(INITIALIZE_SANDBOX_FROM_IFRAME, f.read())

    def test_built_page_bootstraps_the_sandbox(self):
        """
        The built page is committed and never re-derived at install time, so it can
        drift from the template - build-h5p needs network access to re-run.
        """
        self.assertIn(
            "window.parent.sandbox.initializeIframe(window)", read_built_page()
        )


class H5PBuiltFilesTestCase(SimpleTestCase):
    def test_ships_the_tooltip(self):
        self.assertIn("H5P.Tooltip=function", read_built_js())

    def test_no_unreferenced_files(self):
        referenced = {
            built_page_name(),
            *re.findall(r'(?:src|href)="([^":]+)"', read_built_page()),
            *css_urls(read_built_css()),
        }
        unreferenced = {
            name
            for name in read_static_files()
            if name not in referenced
            and not name.endswith((".LICENSE.txt", ".gz", ".file_size"))
        }
        self.assertEqual(unreferenced, set())


class H5PBuiltStylesTestCase(SimpleTestCase):
    """
    The vendor bump imports every stylesheet upstream lists in H5PCore::$styles.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.css = read_built_css()

    def test_declares_the_h5p_icon_font(self):
        self.assertRegex(self.css, r"@font-face\{[^}]*font-family:h5p;")

    def test_defines_the_theme_variables(self):
        self.assertIn("--h5p-theme-main-cta-base:", self.css)

    def test_theme_font_applies_without_the_h5p_iframe_class(self):
        """
        Upstream only sets the theme font under html.h5p-iframe, which H5P adds
        to iframes it writes itself; Kolibri's externalEmbed page never has it.
        """
        self.assertRegex(
            self.css,
            r"(^|\})\.h5p-theme\{font-family:var\(--h5p-theme-font-name\)\}",
        )

    def test_tooltip_is_placed_in_the_viewport(self):
        self.assertIn("position:fixed", last_rule(self.css, ".h5p-tooltip"))

    def test_styles_tables(self):
        self.assertRegex(self.css, r"[{}]figure\.table\{")

    def test_overrides_follow_upstream_rules(self):
        self.assertIn(
            "box-shadow:0 0 6px 6px",
            last_rule(self.css, ".h5p-confirmation-dialog-popup"),
        )

    def test_referenced_files_exist(self):
        missing = {
            url
            for url in css_urls(self.css)
            if not os.path.exists(os.path.join(STATIC_DIR, url))
        }
        self.assertEqual(missing, set())
