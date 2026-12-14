import gzip
from unittest import mock

from django.http import HttpResponse
from django.template import engines
from django.template.response import TemplateResponse
from django.test import RequestFactory
from django.test import SimpleTestCase
from django.test import TestCase
from django.urls import reverse
from django.utils import translation
from django.views.generic.base import View

from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.decorators import _cached_view_targets
from kolibri.core.decorators import _CachedBody
from kolibri.core.decorators import BODY_CACHE_REFRESH
from kolibri.core.decorators import BODY_CACHE_TTL
from kolibri.core.decorators import cache_no_user_data
from kolibri.core.decorators import InvalidQueryParamsException
from kolibri.core.decorators import ParamValidator
from kolibri.core.decorators import warm_cached_views
from kolibri.core.utils.cache import process_cache
from kolibri.plugins.user_auth.views import UserAuthView

USER_AUTH_VIEW_NAME = "kolibri:kolibri.plugins.user_auth:user_auth"


def run_inline(target):
    target()


class ParamValidatorTestCase(SimpleTestCase):
    def test_eq_constraint_message_says_equal_to(self):
        validator = ParamValidator("count")
        validator.set_type(int)
        validator.eq = 5

        with self.assertRaises(InvalidQueryParamsException) as ctx:
            validator.check_value_constraints(7)

        self.assertIn("must be equal to 5", str(ctx.exception))

    def test_invalid_bool_param_raises_query_params_exception(self):
        validator = ParamValidator("flag")
        validator.set_type(bool)

        with self.assertRaises(InvalidQueryParamsException):
            validator.check_non_tuple_types("yes")


class CacheNoUserDataTestCase(SimpleTestCase):
    def setUp(self):
        process_cache.clear()
        self.factory = RequestFactory()
        self.device_settings = {
            "subset_of_users_device": False,
            "cache_generation": "generation-a",
        }
        device_setting = mock.patch(
            "kolibri.core.decorators.get_device_setting",
            side_effect=self.device_settings.__getitem__,
        )
        device_setting.start()
        self.addCleanup(device_setting.stop)

    def _request(self, path="/en/learn/", **extra):
        request = self.factory.get(path, **extra)
        request.session = {}
        return request

    def _view(self):
        # Each render returns a distinct body, so a stale read is distinguishable
        # from a fresh one.
        render_count = []

        @cache_no_user_data
        class CachedView(View):
            def dispatch(self, request, *args, **kwargs):
                render_count.append(1)
                return HttpResponse(f"body-{len(render_count)}")

        return CachedView().dispatch, render_count

    def _template_view(self):
        # The real cached views all return an unrendered TemplateResponse.
        @cache_no_user_data
        class CachedTemplateView(View):
            def dispatch(self, request, *args, **kwargs):
                return TemplateResponse(
                    request, engines["django"].from_string("body-{{ n }}"), {"n": 1}
                )

        return CachedTemplateView().dispatch

    def _get_only_view(self):
        # Like the real cached views: Django's dispatch picks the handler, so only
        # GET (and HEAD, which Django maps to it) is allowed.
        render_count = []

        @cache_no_user_data
        class CachedGetView(View):
            def get(self, request, *args, **kwargs):
                render_count.append(1)
                return HttpResponse(f"body-{len(render_count)}")

        return CachedGetView.as_view(), render_count

    def _method_request(self, method, path="/en/learn/"):
        request = getattr(self.factory, method)(path)
        request.session = {}
        return request

    def test_a_disallowed_method_gets_405_before_the_page_is_cached(self):
        view, render_count = self._get_only_view()

        response = view(self._method_request("post"))

        self.assertEqual(response.status_code, 405)
        self.assertEqual(len(render_count), 0)

    def test_a_disallowed_method_gets_405_after_the_page_is_cached(self):
        view, render_count = self._get_only_view()

        view(self._method_request("get"))
        response = view(self._method_request("post"))

        self.assertEqual(response.status_code, 405)
        self.assertNotIn(b"body-1", response.content)
        self.assertEqual(len(render_count), 1)

    def test_get_and_head_are_served_from_the_cache(self):
        view, render_count = self._get_only_view()

        view(self._method_request("get"))
        get = view(self._method_request("get"))
        head = view(self._method_request("head"))

        self.assertEqual(get.status_code, 200)
        self.assertEqual(head.status_code, 200)
        self.assertEqual(gzip.decompress(get.content), b"body-1")
        self.assertEqual(len(render_count), 1)

    def test_renders_once_then_serves_the_shared_body(self):
        view, render_count = self._view()

        first = view(self._request())
        second = view(self._request())

        self.assertEqual(gzip.decompress(first.content), b"body-1")
        self.assertEqual(gzip.decompress(second.content), b"body-1")
        self.assertEqual(second["Vary"], "Accept-Encoding")
        self.assertEqual(len(render_count), 1)

        # A different path is cached separately.
        view(self._request("/en/coach/"))
        self.assertEqual(len(render_count), 2)

    def test_serves_stale_body_while_refreshing_in_background(self):
        view, render_count = self._view()
        base = 1000.0
        stale = base + BODY_CACHE_REFRESH + 100  # well past the refresh deadline

        with mock.patch("kolibri.core.decorators._spawn", run_inline):
            with mock.patch("kolibri.core.decorators.time.time", return_value=base):
                view(self._request())  # caches body-1
            with mock.patch("kolibri.core.decorators.time.time", return_value=stale):
                served = view(self._request())
            with mock.patch(
                "kolibri.core.decorators.time.time", return_value=stale + 1
            ):
                after = view(self._request())

        # Entry never hard-expires: stale is served past the deadline, then replaced.
        self.assertEqual(gzip.decompress(served.content), b"body-1")
        self.assertEqual(gzip.decompress(after.content), b"body-2")
        self.assertEqual(len(render_count), 2)

    def test_a_single_user_device_re_renders_rather_than_serving_stale(self):
        view, render_count = self._view()
        self.device_settings["subset_of_users_device"] = True
        base = 1000.0
        stale = base + BODY_CACHE_REFRESH + 100

        with mock.patch("kolibri.core.decorators._spawn") as spawn:
            with mock.patch("kolibri.core.decorators.time.time", return_value=base):
                view(self._request())
            with mock.patch("kolibri.core.decorators.time.time", return_value=stale):
                served = view(self._request())

        # No herd to shield, so the single user gets the fresh body inline.
        self.assertEqual(gzip.decompress(served.content), b"body-2")
        self.assertEqual(len(render_count), 2)
        spawn.assert_not_called()

    def test_a_new_cache_generation_renders_before_the_refresh_deadline(self):
        view, render_count = self._view()

        with mock.patch("kolibri.core.decorators.time.time", return_value=1000.0):
            view(self._request())
            self.device_settings["cache_generation"] = "generation-b"
            gzipped = view(self._request())
            plain = view(self._request(HTTP_ACCEPT_ENCODING="identity"))

        self.assertEqual(gzip.decompress(gzipped.content), b"body-2")
        self.assertEqual(plain.content, b"body-2")
        self.assertEqual(len(render_count), 2)

    def test_a_previous_generation_etag_does_not_revalidate(self):
        view, _ = self._view()

        old_etag = view(self._request())["ETag"]
        self.device_settings["cache_generation"] = "generation-b"
        response = view(self._request(HTTP_IF_NONE_MATCH=old_etag))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(gzip.decompress(response.content), b"body-2")

    def test_stored_body_hard_expires_so_orphaned_entries_do_not_accumulate(self):
        view, _ = self._view()

        with mock.patch.object(
            process_cache, "set", wraps=process_cache.set
        ) as cache_set:
            view(self._request())

        # process_cache is disk- or Redis-backed, so a body stored without a
        # timeout would outlive both the version and the language that keyed it.
        self.assertEqual(cache_set.call_args[0][2], BODY_CACHE_TTL)

    def test_refresh_deadline_is_jittered_back_from_the_full_window(self):
        view, _ = self._view()

        # Read under the same patched clock the entry was stored with, or its
        # BODY_CACHE_TTL expiry reads as long past.
        with mock.patch("kolibri.core.decorators.time.time", return_value=1000.0):
            with mock.patch("kolibri.core.decorators.random.uniform", return_value=2.0):
                view(self._request())
            # Bodies stored in one burst must not all come due in the same instant.
            _, refresh_at = process_cache.get(_CachedBody._keys("/en/learn/")[0])
        self.assertEqual(refresh_at, 1000.0 + BODY_CACHE_REFRESH - 2.0)

    def test_serves_304_to_a_client_that_already_has_the_body(self):
        view, render_count = self._view()

        first = view(self._request())
        etag = first["ETag"]
        conditional = view(self._request(HTTP_IF_NONE_MATCH=etag))

        # Client already holds the body: revalidate to 304, no re-fetch, no re-render.
        self.assertEqual(conditional.status_code, 304)
        self.assertFalse(conditional.content)
        self.assertEqual(len(render_count), 1)

    def test_stores_and_serves_a_gzipped_body(self):
        view, _ = self._view()

        response = view(self._request())

        self.assertEqual(response["Content-Encoding"], "gzip")
        self.assertEqual(response["Content-Length"], str(len(response.content)))
        self.assertEqual(gzip.decompress(response.content), b"body-1")

    def test_serves_the_plain_body_to_a_client_that_does_not_accept_gzip(self):
        view, render_count = self._view()

        view(self._request())
        response = view(self._request(HTTP_ACCEPT_ENCODING="identity"))

        # Both encodings come from one stored render, as for static assets.
        self.assertFalse(response.has_header("Content-Encoding"))
        self.assertEqual(response.content, b"body-1")
        self.assertEqual(response["Content-Length"], str(len(b"body-1")))
        self.assertEqual(len(render_count), 1)

    def test_each_encoding_gets_its_own_etag(self):
        view, _ = self._view()

        gzipped = view(self._request())
        plain = view(self._request(HTTP_ACCEPT_ENCODING="identity"))

        # Distinct representations must not share an ETag, or a conditional GET
        # would 304 a client holding the other encoding.
        self.assertNotEqual(gzipped["ETag"], plain["ETag"])
        self.assertEqual(gzipped["Vary"], "Accept-Encoding")
        self.assertEqual(plain["Vary"], "Accept-Encoding")

    def test_renders_and_stores_both_encodings_of_a_template_response(self):
        view = self._template_view()

        gzipped = view(self._request())
        plain = view(self._request(HTTP_ACCEPT_ENCODING="identity"))

        # An unrendered TemplateResponse must survive rendering, copying for the
        # second encoding, and the round trip through the cache.
        self.assertEqual(gzip.decompress(gzipped.content), b"body-1")
        self.assertEqual(plain.content, b"body-1")
        self.assertNotEqual(gzipped["ETag"], plain["ETag"])

    def test_conditional_get_matches_only_the_encoding_the_client_holds(self):
        view, _ = self._view()

        plain_etag = view(self._request(HTTP_ACCEPT_ENCODING="identity"))["ETag"]
        revalidated = view(
            self._request(
                HTTP_ACCEPT_ENCODING="identity", HTTP_IF_NONE_MATCH=plain_etag
            )
        )
        crossed = view(self._request(HTTP_IF_NONE_MATCH=plain_etag))

        self.assertEqual(revalidated.status_code, 304)
        # A gzip client holding the plain ETag must get the body, not a 304.
        self.assertEqual(crossed.status_code, 200)
        self.assertEqual(gzip.decompress(crossed.content), b"body-1")


class CachedViewTargetsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        provision_device()

    def test_discovers_registered_views_from_the_urlconf(self):
        targets = dict(_cached_view_targets())

        # Decorated views across plugins must be discoverable for warming.
        for name in (
            USER_AUTH_VIEW_NAME,
            "kolibri:kolibri.plugins.learn:learn",
            "kolibri:kolibri.plugins.device:device_management",
        ):
            self.assertIn(name, targets)
        self.assertIs(targets[USER_AUTH_VIEW_NAME].view_class, UserAuthView)

    def test_every_discovered_name_is_reversible(self):
        # Bad namespace assembly would make reverse() raise and silently skip the
        # view at warm time.
        with translation.override("en"):
            for name, _callback in _cached_view_targets():
                reverse(name)


class WarmCachedViewsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        provision_device()

    def setUp(self):
        process_cache.clear()

    def test_warms_each_view_once_in_the_device_language(self):
        calls = []

        def callback(request):
            calls.append((request.path, translation.get_language()))
            return HttpResponse("shell")

        def fake_reverse(name):
            return f"/{translation.get_language()}/{name}/"

        with mock.patch(
            "kolibri.core.decorators._cached_view_targets",
            return_value=[("learn", callback), ("auth", callback)],
        ), mock.patch("kolibri.core.decorators.reverse", fake_reverse), mock.patch(
            "kolibri.core.decorators.get_device_language", return_value="es-es"
        ), mock.patch("kolibri.core.decorators.connections"):
            warm_cached_views()

        # Each cached view is warmed exactly once, in the device language.
        # Other languages are not warmed at startup; they load lazily.
        self.assertEqual(calls, [("/es-es/learn/", "es-es"), ("/es-es/auth/", "es-es")])

    def test_does_not_warm_on_a_single_user_device(self):
        calls = []

        def callback(request):
            calls.append(request.path)
            return HttpResponse("shell")

        with mock.patch(
            "kolibri.core.decorators._cached_view_targets",
            return_value=[("learn", callback)],
        ), mock.patch(
            "kolibri.core.decorators.reverse", return_value="/x/"
        ), mock.patch(
            "kolibri.core.decorators.get_device_setting", return_value=True
        ), mock.patch("kolibri.core.decorators.connections"):
            warm_cached_views()

        # One user, no startup burst: the renders would come out of their own
        # responsiveness, and the cold-miss path serves them fresh anyway.
        self.assertEqual(calls, [])

    def test_falls_back_to_settings_language_when_device_language_missing(self):
        calls = []

        def callback(request):
            calls.append(translation.get_language())
            return HttpResponse("shell")

        with mock.patch(
            "kolibri.core.decorators._cached_view_targets",
            return_value=[("learn", callback)],
        ), mock.patch(
            "kolibri.core.decorators.reverse", return_value="/x/"
        ), mock.patch(
            "kolibri.core.decorators.get_device_language", return_value=None
        ), mock.patch(
            "kolibri.core.decorators.get_settings_language", return_value="ar"
        ), mock.patch("kolibri.core.decorators.connections"):
            warm_cached_views()

        self.assertEqual(calls, ["ar"])
