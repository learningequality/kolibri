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


def rules(css, selector):
    return re.findall(
        rf"(?:^|\}})(?:[^{{}}]*,)?{re.escape(selector)}(?:,[^{{}}]*)?\{{([^}}]*)", css
    )


def last_rule(css, selector):
    return rules(css, selector)[-1]


def declared(css, selector, prop):
    values = [
        value
        for body in rules(css, selector)
        for name, _, value in (
            declaration.partition(":") for declaration in body.split(";")
        )
        if name == prop
    ]
    return values[-1] if values else None


H5P_IFRAME_ROOT = r'<html[^>]*class="h5p-iframe"'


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

    def test_template_marks_the_page_as_an_h5p_iframe(self):
        """
        Upstream H5P scopes core styles to html.h5p-iframe, as set by its own
        embed.php and by h5p.js on iframes it writes.
        """
        with open(TEMPLATE, encoding="utf-8") as f:
            self.assertRegex(f.read(), H5P_IFRAME_ROOT)

    def test_built_page_marks_the_page_as_an_h5p_iframe(self):
        self.assertRegex(read_built_page(), H5P_IFRAME_ROOT)


class H5PBuiltFilesTestCase(SimpleTestCase):
    def test_ships_the_tooltip(self):
        self.assertIn("H5P.Tooltip=function", read_built_js())

    def test_license_banners_name_shipped_files(self):
        banners = re.findall(
            r"For license information please see (\S+\.LICENSE\.txt)", read_built_js()
        )
        self.assertNotEqual(banners, [])
        self.assertEqual(set(banners) - read_static_files(), set())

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

    def test_themed_tooltip_uses_the_theme_background(self):
        self.assertIn(
            "background-color:var(--h5p-theme-text-secondary)",
            last_rule(self.css, ".h5p-iframe:has(.h5p-theme) .h5p-tooltip"),
        )

    def test_page_body_has_no_margin(self):
        self.assertIn("margin:0", last_rule(self.css, "html.h5p-iframe>body"))

    def test_theme_sets_the_font(self):
        self.assertRegex(
            last_rule(self.css, "html.h5p-iframe .h5p-theme"),
            r"font-family:var\(\s*--h5p-theme-font-name\s*\)",
        )

    def test_content_follows_the_text_size_setting(self):
        self.assertEqual(
            declared(self.css, "html.h5p-iframe .h5p-content", "text-size-adjust"),
            "auto",
        )

    def test_content_sets_the_font_size(self):
        self.assertEqual(
            declared(self.css, "html.h5p-iframe .h5p-content", "font-size"), "16px"
        )

    def test_container_hides_overflow(self):
        self.assertIn(
            "overflow:hidden", last_rule(self.css, "html.h5p-iframe .h5p-container")
        )

    def test_content_line_height_scales_with_font_size(self):
        self.assertEqual(
            declared(self.css, "html.h5p-iframe .h5p-content", "line-height"), "1.5"
        )

    def test_fullscreen_content_fills_the_height(self):
        self.assertIn(
            "height:100%",
            last_rule(self.css, "html.h5p-iframe .h5p-fullscreen .h5p-content"),
        )

    def test_tooltip_is_placed_in_the_viewport(self):
        self.assertIn("position:fixed", last_rule(self.css, ".h5p-tooltip"))

    def test_styles_tables(self):
        self.assertIn("display:table", last_rule(self.css, ".h5p-iframe figure.table"))

    def test_styles_table_contents(self):
        self.assertIn(
            "border-collapse:collapse",
            last_rule(self.css, ".h5p-iframe figure.table table"),
        )

    def test_flattens_nested_confirmation_dialog_rules(self):
        self.assertIn(
            "opacity:0",
            last_rule(
                self.css,
                ".h5p-confirmation-dialog-background.hiding .h5p-confirmation-dialog-popup",
            ),
        )

    def test_has_no_nesting_selectors(self):
        self.assertNotIn("&", self.css)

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
