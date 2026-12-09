from django.conf import settings
from django.http import HttpResponseNotAllowed
from django.test import override_settings
from django.test import TestCase
from django.urls import reverse
from django.urls import translate_url
from django.utils.translation import get_language
from django.utils.translation import LANGUAGE_SESSION_KEY


@override_settings(LANGUAGE_CODE="en")
class I18NTests(TestCase):
    databases = "__all__"
    """
    Tests set_language view in kolibri/core/views.py
    Copied from https://github.com/django/django/blob/stable/1.11.x/tests/view_tests/tests/test_i18n.py
    """

    def _get_inactive_language_code(self):
        """Return language code for a language which is not activated."""
        current_language = get_language()
        return next(
            code for code, name in settings.LANGUAGES if code != current_language
        )

    def test_setlang(self):
        """
        The set_language view can be used to change the session language.
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)

    def test_setlang_next_valid(self):
        """
        The set_language view can be used to change the session language.
        The user is redirected to the "next" argument.
        """
        lang_code = self._get_inactive_language_code()
        next_url = reverse("kolibri:kolibri.plugins.learn:learn")
        post_data = {"language": lang_code, "next": next_url}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:kolibri.plugins.learn:learn"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)

    def test_setlang_next_invalid(self):
        """
        The set_language view can be used to change the session language.
        The user is redirected to user redirect if the "next" argument is invalid.
        """
        lang_code = self._get_inactive_language_code()
        next_url = "/not/a/real/url"
        post_data = {"language": lang_code, "next": next_url}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)

    def _post_next(self, next_url, **extra):
        return self.client.post(
            reverse("kolibri:core:set_language"), {"next": next_url, **extra}
        )

    def test_setlang_next_malformed(self):
        lang_code = self._get_inactive_language_code()
        self.client.post(reverse("kolibri:core:set_language"), {"language": lang_code})
        for next_url in ("http://[::1", "http://["):
            for extra in ({"language": "en"}, {}):
                with self.subTest(next=next_url, **extra):
                    response = self._post_next(next_url, **extra)
                    self.assertEqual(response.status_code, 400)
                    self.assertTrue(response["Content-Type"].startswith("text/plain"))
                    self.assertEqual(
                        self.client.session[LANGUAGE_SESSION_KEY], lang_code
                    )

    def test_setlang_next_offsite_returns_same_origin_path(self):
        lang_code = self._get_inactive_language_code()
        for next_url in (
            "https://evil.example/en/learn/",
            "//evil.example/en/learn/",
            "http://testserver//evil.example/en/learn/",
            "/\\evil.example/en/learn/",
            "/\t/evil.example/en/learn/",
        ):
            with self.subTest(next=next_url):
                response = self._post_next(next_url, language=lang_code)
                self.assertEqual(response.status_code, 200)
                body = response.content.decode("utf-8")
                self.assertNotIn("evil.example", body)
                self.assertRegex(body, r"^/[^/\\]")

    def test_setlang_next_other_host_keeps_kolibri_path(self):
        lang_code = self._get_inactive_language_code()
        response = self._post_next(
            "http://192.168.1.5:8080/en/learn/#/home", language=lang_code
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:kolibri.plugins.learn:learn"), lang_code)
            + "#/home",
        )

    def test_setlang_next_same_origin_absolute_returns_relative_path(self):
        lang_code = self._get_inactive_language_code()
        response = self._post_next(
            "http://testserver/en/learn/?a=1#/home", language=lang_code
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:kolibri.plugins.learn:learn"), lang_code)
            + "?a=1#/home",
        )

    def test_setlang_next_markup_is_escaped_as_plain_text(self):
        lang_code = self._get_inactive_language_code()
        response = self._post_next(
            "/en/learn/?<script>alert(1)</script>", language=lang_code
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        body = response.content.decode("utf-8")
        self.assertNotIn("<", body)
        self.assertIn("%3Cscript%3E", body)

    def test_setlang_null(self):
        """
        The set_language view can be used to change the session language.
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)
        post_data = {}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        current_language = get_language()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), current_language),
        )
        self.assertNotIn(LANGUAGE_SESSION_KEY, self.client.session)

    def test_setlang_null_next_valid(self):
        """
        The set_language view can be used to change the session language.
        The user is redirected to the "next" argument.
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)
        next_url = reverse("kolibri:kolibri.plugins.learn:learn")
        post_data = {"next": next_url}
        current_language = get_language()
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(
                reverse("kolibri:kolibri.plugins.learn:learn"), current_language
            ),
        )
        self.assertNotIn(LANGUAGE_SESSION_KEY, self.client.session)

    def test_setlang_null_next_invalid(self):
        """
        The set_language view can be used to change the session language.
        The user is redirected to user redirect if the "next" argument is invalid.
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)
        next_url = "/not/a/real/url"
        post_data = {"next": next_url}
        response = self.client.post(reverse("kolibri:core:set_language"), post_data)
        current_language = get_language()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), current_language),
        )
        self.assertNotIn(LANGUAGE_SESSION_KEY, self.client.session)

    def test_setlang_get(self):
        """
        The set_language view is forbidden to be accessed via GET
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.get(reverse("kolibri:core:set_language"), data=post_data)
        self.assertEqual(type(response), HttpResponseNotAllowed)

    def test_setlang_for_ajax(self):
        """
        The set_language view returns 200 for AJAX calls by default.
        """
        lang_code = self._get_inactive_language_code()
        post_data = {"language": lang_code}
        response = self.client.post(
            reverse("kolibri:core:set_language"),
            post_data,
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.content.decode("utf-8"),
            translate_url(reverse("kolibri:core:redirect_user"), lang_code),
        )
        self.assertEqual(self.client.session[LANGUAGE_SESSION_KEY], lang_code)
