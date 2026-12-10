from typing import ClassVar
from unittest.mock import patch

import requests
from django.conf import settings
from django.urls import reverse
from django.urls.exceptions import NoReverseMatch
from django.utils.translation import LANGUAGE_SESSION_KEY

from kolibri.core.auth.constants import role_kinds
from kolibri.core.auth.constants import user_kinds
from kolibri.core.auth.test.helpers import clear_process_cache
from kolibri.core.auth.test.helpers import create_superuser
from kolibri.core.auth.test.helpers import KolibriAPITestCase as APITestCase
from kolibri.core.auth.test.helpers import provision_device
from kolibri.core.auth.test.test_api import DUMMY_PASSWORD
from kolibri.core.auth.test.test_api import FacilityFactory
from kolibri.core.auth.test.test_api import FacilityUserFactory
from kolibri.core.device.hooks import SetupHook
from kolibri.core.device.translation import get_settings_language
from kolibri.core.device.utils import LANDING_PAGE_LEARN
from kolibri.core.discovery.test.helpers import mock_response
from kolibri.core.hooks import RoleBasedRedirectHook
from kolibri.core.views import get_url_by_role


def mock_external_request(session, method, url, *args, **kwargs):
    """
    Give any outbound HTTP request a successful response, so that views
    proxying to external services (the Kolibri Data Portal token validation,
    the Studio remote channel lookup) can be smoke tested without depending
    on those services.

    The device-info endpoint returns an object, which NetworkClient.connect()
    parses when validating a reserved peer like Studio; every other proxied
    endpoint returns a list.
    """
    response = mock_response(200)
    response.url = url
    if "api/public/info" not in url:
        response.json.return_value = []
    return response


def without_learn_redirect():
    learn_url = reverse("kolibri:kolibri.plugins.learn:learn")
    return patch.object(
        RoleBasedRedirectHook,
        "_registered_hooks",
        {
            unique_id: hook
            for unique_id, hook in RoleBasedRedirectHook._registered_hooks.items()
            if hook.url != learn_url
        },
    )


class BeforeDeviceProvisionTests(APITestCase):
    databases = "__all__"

    def setUp(self):
        clear_process_cache()

    def test_unprovisioned_root_without_a_setup_hook_redirects_by_role(self):
        # `SetupHook.provision_url` is a bound classmethod, so its truthiness
        # never says whether a plugin registered one: with no hook registered
        # the call raised StopIteration.
        with patch.object(SetupHook, "_registered_hooks", {}):
            response = self.client.get(reverse("kolibri:core:root_redirect"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"), get_url_by_role(user_kinds.ANONYMOUS)
        )

    def test_redirect_to_setup_wizard(self):
        response = self.client.get(reverse("kolibri:core:root_redirect"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"),
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard"),
        )

    def test_learn_plugin_redirects_to_setup_wizard(self):
        response = self.client.get(reverse("kolibri:kolibri.plugins.learn:learn"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"),
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard"),
        )

    def test_coach_plugin_redirects_to_setup_wizard(self):
        response = self.client.get(reverse("kolibri:kolibri.plugins.coach:coach"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"),
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard"),
        )

    def test_facility_plugin_redirects_to_setup_wizard(self):
        response = self.client.get(
            reverse("kolibri:kolibri.plugins.facility:facility_management")
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"),
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard"),
        )

    @patch("kolibri.core.webpack.hooks.WebpackBundleHook.get_by_unique_id")
    @patch("kolibri.core.webpack.hooks.WebpackBundleHook.bundle", return_value=[])
    @patch(
        "kolibri.core.content.hooks.SandboxedContentViewerHook.sandbox_handler_url",
        None,
    )
    def test_setup_wizard_not_redirected(self, *mocks):
        response = self.client.get(
            reverse("kolibri:kolibri.plugins.setup_wizard:setupwizard")
        )
        self.assertEqual(response.status_code, 200)

    def test_api_endpoint_not_redirected(self):
        response = self.client.get("/api/device/deviceinfo/")
        self.assertEqual(response.status_code, 403)

    def test_set_language_not_redirected(self):
        response = self.client.post(
            reverse("kolibri:core:set_language"),
            {"language": "es"},
        )
        self.assertEqual(response.status_code, 200)

    def test_logout_not_redirected_by_middleware(self):
        response = self.client.get(reverse("kolibri:core:logout"))
        # logout_view redirects to redirect_user, not directly to setup wizard.
        # If the middleware intercepted this, it would redirect straight to
        # the setup wizard URL instead.
        self.assertEqual(response.status_code, 302)
        self.assertIn("redirectuser", response.get("location"))

    def test_unsupported_browser_not_redirected(self):
        response = self.client.get(reverse("kolibri:core:unsupported"))
        self.assertEqual(response.status_code, 200)

    def test_unknown_url_not_redirected(self):
        response = self.client.get("/nonexistent/path/that/does/not/resolve/")
        self.assertEqual(response.status_code, 404)


class KolibriTagNavigationTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        facility = cls.facility = FacilityFactory.create()
        cls.learner = FacilityUserFactory.create(facility=facility)
        cls.facility_coach = FacilityUserFactory.create(facility=facility)
        facility.add_role(cls.facility_coach, "coach")
        cls.class_coach = FacilityUserFactory.create(facility=facility)
        facility.add_role(cls.class_coach, "classroom assignable coach")
        cls.superuser = create_superuser(cls.facility)

    def tearDown(self):
        self.client.logout()

    def _assert_location_reverse_url(self, url_name):
        response = self.client.get(reverse("kolibri:core:root_redirect"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.get("location"), reverse(url_name))

    def test_anonymous_user_is_redirected_to_user_plugin(self):
        self._assert_location_reverse_url("kolibri:kolibri.plugins.user_auth:user_auth")

    def test_superuser_is_redirected_to_device_plugin(self):
        self.client.login(username=self.superuser.username, password=DUMMY_PASSWORD)
        self._assert_location_reverse_url(
            "kolibri:kolibri.plugins.device:device_management"
        )

    def test_learner_is_redirected_to_learn_plugin(self):
        self.client.login(username=self.learner.username, password=DUMMY_PASSWORD)
        self._assert_location_reverse_url("kolibri:kolibri.plugins.learn:learn")

    def test_facility_coach_is_redirected_to_coach_plugin(self):
        self.client.login(
            username=self.facility_coach.username, password=DUMMY_PASSWORD
        )
        self._assert_location_reverse_url("kolibri:kolibri.plugins.coach:coach")

    def test_class_coach_is_redirected_to_coach_plugin(self):
        self.client.login(username=self.class_coach.username, password=DUMMY_PASSWORD)
        self._assert_location_reverse_url("kolibri:kolibri.plugins.coach:coach")


class OnMyOwnRootRedirectTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device()
        facility = FacilityFactory.create()
        facility.on_my_own_setup = True
        cls.superuser = create_superuser(facility)

    def setUp(self):
        self.client.login(username=self.superuser.username, password=DUMMY_PASSWORD)

    def test_superuser_is_redirected_to_learn_plugin(self):
        response = self.client.get(reverse("kolibri:core:root_redirect"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"), reverse("kolibri:kolibri.plugins.learn:learn")
        )

    def test_superuser_is_redirected_to_device_plugin_when_learn_is_disabled(self):
        with without_learn_redirect():
            response = self.client.get(reverse("kolibri:core:root_redirect"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.get("location"),
            reverse("kolibri:kolibri.plugins.device:device_management"),
        )


class LearnLandingPageRedirectTestCase(APITestCase):
    databases = "__all__"

    @classmethod
    def setUpTestData(cls):
        provision_device(landing_page=LANDING_PAGE_LEARN)
        FacilityFactory.create()

    def _assert_redirect(self, from_url_name, to_url_name):
        response = self.client.get(reverse(from_url_name))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.get("location"), reverse(to_url_name))

    def test_anonymous_user_is_redirected_to_learn_plugin(self):
        self._assert_redirect(
            "kolibri:core:root_redirect", "kolibri:kolibri.plugins.learn:learn"
        )

    def test_anonymous_user_is_redirected_to_user_plugin_when_learn_is_disabled(
        self,
    ):
        with without_learn_redirect():
            self._assert_redirect(
                "kolibri:core:root_redirect",
                "kolibri:kolibri.plugins.user_auth:user_auth",
            )

    def test_guest_is_redirected_to_learn_plugin(self):
        self._assert_redirect(
            "kolibri:core:guest", "kolibri:kolibri.plugins.learn:learn"
        )

    def test_guest_is_redirected_to_user_plugin_when_learn_is_disabled(self):
        with without_learn_redirect():
            self._assert_redirect(
                "kolibri:core:guest", "kolibri:kolibri.plugins.user_auth:user_auth"
            )


class AllUrlsTest(APITestCase):
    databases = "__all__"

    # Allow codes that may indicate a poorly formed response
    # 412 is returned from endpoints that have required GET params when these are not supplied
    allowed_http_codes: ClassVar[list] = [200, 301, 302, 400, 401, 403, 404, 405, 412]

    def setUp(self):
        provision_device()

    def check_responses(self, credentials=None):  # noqa: C901
        r"""
        This is a very liberal test, we are mostly just concerned with making sure
        that no pages throw errors (500).
        Adapted from:
        http://stackoverflow.com/questions/14454001/list-all-suburls-and-check-if-broken-in-python#answer-19162337
        Test all pattern in root urlconf and included ones.
        Do GET requests only.
        A pattern is skipped if any of the conditions applies:
            - pattern has no name in urlconf
            - pattern expects any positional parameters
            - pattern expects keyword parameters that are not specified in @default_kwargs
        If response code is not in @allowed_http_codes, fail the test.
        if @credentials dict is specified (e.g. username and password),
            login before run tests.
        If @logout_url is specified, then check if we accidentally logged out
            the client while testing, and login again
        Specify @default_kwargs to be used for patterns that expect keyword parameters,
            e.g. if you specify default_kwargs={'username': 'testuser'}, then
            for pattern re_path(r'^accounts/(?P<username>[\.\w-]+)/$'
            the url /accounts/testuser/ will be tested.
        If @quiet=False, print all the urls checked. If status code of the response is not 200,
            print the status code.
        """
        if not credentials:
            credentials = {}

        def check_urls(urlpatterns, prefix=""):  # noqa: C901
            failures = []
            if credentials:
                self.client.login(**credentials)
            for pattern in urlpatterns:
                if hasattr(pattern, "url_patterns"):
                    # this is an included urlconf
                    new_prefix = prefix
                    if pattern.namespace:
                        new_prefix = (
                            prefix + (":" if prefix else "") + pattern.namespace
                        )
                    check_urls(pattern.url_patterns, prefix=new_prefix)
                skip = False
                regex = pattern.pattern.regex
                if regex.groups > 0:
                    skip = True
                if hasattr(pattern, "name") and pattern.name:
                    name = pattern.name
                else:
                    # if pattern has no name, skip it
                    skip = True
                    name = ""
                fullname = (prefix + ":" + name) if prefix else name
                if not skip:
                    try:
                        url = reverse(fullname)
                        response = self.client.get(url)
                        if response.status_code not in self.allowed_http_codes:
                            failures.append(
                                f"{url} gave status code {response.status_code}"
                            )
                        if url == reverse("kolibri:core:logout"):
                            self.client.login(**credentials)
                    except NoReverseMatch:
                        pass
            self.assertFalse(failures, "\n".join(failures))

        with patch(
            "kolibri.core.webpack.hooks.WebpackBundleHook.bundle", return_value=[]
        ), patch(
            "kolibri.core.webpack.hooks.WebpackBundleHook.get_by_unique_id"
        ), patch(
            "kolibri.core.content.hooks.SandboxedContentViewerHook.sandbox_handler_url",
            None,
        ), patch.object(requests.Session, "request", mock_external_request):
            # Imported under the patches above.
            from kolibri.deployment.default.urls import urlpatterns  # noqa: PLC0415

            check_urls(urlpatterns)

    def test_anonymous_responses(self):
        self.check_responses()

    def test_learner_responses(self):
        user = FacilityUserFactory.create()
        self.check_responses(
            credentials={"username": user.username, "password": DUMMY_PASSWORD}
        )

    def test_coach_responses(self):
        user = FacilityUserFactory.create()
        user.facility.add_role(user, role_kinds.COACH)
        self.check_responses(
            credentials={"username": user.username, "password": DUMMY_PASSWORD}
        )

    def test_admin_responses(self):
        user = FacilityUserFactory.create()
        user.facility.add_role(user, role_kinds.ADMIN)
        self.check_responses(
            credentials={"username": user.username, "password": DUMMY_PASSWORD}
        )

    def test_superuser_responses(self):
        facility = FacilityFactory.create()
        user = create_superuser(facility)
        self.check_responses(
            credentials={"username": user.username, "password": DUMMY_PASSWORD}
        )


class LogoutLanguagePersistenceTest(APITestCase):
    databases = "__all__"

    def setUp(self):
        provision_device()
        facility = FacilityFactory.create()
        user = create_superuser(facility)
        self.credentials = {"username": user.username, "password": DUMMY_PASSWORD}

    def test_persistent_language_on_namespaced_logout(self):
        # Test that namespaced /{lang_code}/logout persists that namespace.
        for lang_code in [lang[0] for lang in settings.LANGUAGES]:
            self.client.login(**self.credentials)
            response = self.client.post(f"/{lang_code}/logout")
            self.assertIn(lang_code, response.url)

    def test_default_language_without_namespaced_logout(self):
        # Test /logout without any in-path language code. Expect default language setting.
        self.client.login(**self.credentials)
        response = self.client.get("/logout")
        self.assertIn(get_settings_language(), response.url)

    def test_persistent_session_language_setting_on_logout(self):
        # Test when set on a session.
        self.client.login(**self.credentials)
        session = self.client.session
        test_lang = settings.LANGUAGES[-1][0]
        session[LANGUAGE_SESSION_KEY] = test_lang
        session.save()
        response = self.client.post("/logout")
        self.assertIn(test_lang, response.url)
