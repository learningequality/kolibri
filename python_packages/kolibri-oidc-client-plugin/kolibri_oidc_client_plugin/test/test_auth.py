import importlib
from unittest.mock import MagicMock
from unittest.mock import patch

from configobj import ConfigObj
from django.core.exceptions import SuspiciousOperation
from django.test import override_settings
from django.test import RequestFactory
from django.test import TestCase

from kolibri.core.auth.models import Facility
from kolibri.core.auth.models import FacilityUser
from kolibri.core.auth.test.helpers import provision_device
from kolibri.utils import conf
from kolibri.utils.options import _get_validator
from kolibri_oidc_client_plugin import options as oidc_options
from kolibri_oidc_client_plugin.auth import OIDCKolibriAuthenticationBackend


def _base_oidc_options(**overrides):
    defaults = {
        key: spec["default"]
        for key, spec in oidc_options.option_spec["OIDCClient"].items()
    }
    defaults.update(overrides)
    return defaults


def _base_django_settings(**overrides):
    settings_dict = {
        "OIDC_OP_TOKEN_ENDPOINT": "https://op.example/token",
        "OIDC_OP_USER_ENDPOINT": "https://op.example/userinfo",
        "OIDC_OP_JWKS_ENDPOINT": "https://op.example/jwks",
        "OIDC_RP_CLIENT_ID": "client-id",
        "OIDC_RP_CLIENT_SECRET": "client-secret",
        "OIDC_RP_SIGN_ALGO": "RS256",
        "OIDC_AUTHENTICATION_CALLBACK_URL": "oidc_client:oidc_authentication_callback",
        "OIDC_VERIFY_SSL": False,
        "OIDC_TOKEN_USE_BASIC_AUTH": True,
        "OIDC_RP_SCOPES": "openid profile email",
        "OIDC_USERNAME_CLAIM": "",
        "OIDC_ALLOWED_DOMAINS": [],
        "OIDC_CREATE_USER": True,
    }
    settings_dict.update(overrides)
    return settings_dict


class OIDCClientSettingsTestCase(TestCase):
    def test_option_spec_definitions_and_validation(self):
        spec = oidc_options.option_spec["OIDCClient"]
        self.assertEqual(
            spec["VERIFY_SSL"],
            {
                "type": "boolean",
                "default": False,
                "envvars": ("KOLIBRI_OIDC_VERIFY_SSL",),
            },
        )
        self.assertEqual(
            spec["SCOPES"],
            {
                "type": "string",
                "default": "openid profile email",
                "envvars": ("KOLIBRI_OIDC_SCOPES",),
            },
        )
        self.assertEqual(
            spec["USERNAME_CLAIM"],
            {
                "type": "string",
                "default": "",
                "envvars": ("KOLIBRI_OIDC_USERNAME_CLAIM",),
            },
        )
        self.assertEqual(
            spec["ALLOWED_DOMAINS"],
            {
                "type": "string",
                "default": "",
                "envvars": ("KOLIBRI_OIDC_ALLOWED_DOMAINS",),
            },
        )

        configspec_lines = ["[OIDCClient]"]
        for name, attrs in spec.items():
            configspec_lines.append(
                f"{name} = {attrs['type']}(default='{attrs['default']}')"
            )
        configspec = ConfigObj(configspec_lines, _inspec=True)
        parsed = ConfigObj(
            {
                "OIDCClient": {
                    "VERIFY_SSL": "true",
                    "SCOPES": "openid email",
                    "USERNAME_CLAIM": "email",
                    "ALLOWED_DOMAINS": "example.org,other.edu",
                }
            },
            configspec=configspec,
        )
        self.assertTrue(parsed.validate(_get_validator()))
        self.assertIs(parsed["OIDCClient"]["VERIFY_SSL"], True)
        self.assertEqual(parsed["OIDCClient"]["SCOPES"], "openid email")
        self.assertEqual(parsed["OIDCClient"]["USERNAME_CLAIM"], "email")
        self.assertEqual(
            parsed["OIDCClient"]["ALLOWED_DOMAINS"], "example.org,other.edu"
        )

    def test_default_settings(self):
        with patch.dict(
            conf.OPTIONS, {"OIDCClient": _base_oidc_options()}, clear=False
        ):
            reloaded = importlib.reload(
                importlib.import_module("kolibri_oidc_client_plugin.settings")
            )
            self.assertIs(reloaded.OIDC_VERIFY_SSL, False)
            self.assertEqual(reloaded.OIDC_RP_SCOPES, "openid profile email")
            self.assertEqual(reloaded.OIDC_USERNAME_CLAIM, "")
            self.assertEqual(reloaded.OIDC_ALLOWED_DOMAINS, [])

    def test_custom_settings_from_options(self):
        custom = _base_oidc_options(
            VERIFY_SSL=True,
            SCOPES="openid email",
            USERNAME_CLAIM="email",
            ALLOWED_DOMAINS="Example.ORG, other.edu , ",
        )
        with patch.dict(conf.OPTIONS, {"OIDCClient": custom}, clear=False):
            reloaded = importlib.reload(
                importlib.import_module("kolibri_oidc_client_plugin.settings")
            )
            self.assertIs(reloaded.OIDC_VERIFY_SSL, True)
            self.assertEqual(reloaded.OIDC_RP_SCOPES, "openid email")
            self.assertEqual(reloaded.OIDC_USERNAME_CLAIM, "email")
            self.assertEqual(
                reloaded.OIDC_ALLOWED_DOMAINS, ["example.org", "other.edu"]
            )


class OIDCKolibriAuthenticationBackendTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.facility = Facility.objects.create(name="Test Facility")
        provision_device(default_facility=cls.facility)

    def setUp(self):
        self.factory = RequestFactory()

    def _authenticate(self, id_token_payload, userinfo_payload):
        backend = OIDCKolibriAuthenticationBackend()
        request = self.factory.get("/oidc/callback/", {"state": "s", "code": "c"})
        request.session = {}

        token_response = MagicMock()
        token_response.json.return_value = {
            "id_token": "fake-id-token",
            "access_token": "fake-access-token",
        }
        token_response.raise_for_status.return_value = None

        userinfo_response = MagicMock()
        userinfo_response.json.return_value = userinfo_payload
        userinfo_response.raise_for_status.return_value = None

        with patch(
            "mozilla_django_oidc.auth.reverse", return_value="/oidc/callback/"
        ), patch(
            "mozilla_django_oidc.auth.requests.post", return_value=token_response
        ), patch(
            "mozilla_django_oidc.auth.requests.get", return_value=userinfo_response
        ), patch.object(backend, "verify_token", return_value=id_token_payload):
            return backend.authenticate(request)

    def test_default_username_fallback_and_no_domain_restriction(self):
        with override_settings(**_base_django_settings()):
            user = self._authenticate(
                id_token_payload={"sub": "123"},
                userinfo_payload={"nickname": "alice", "email": "alice@gmail.com"},
            )
            self.assertIsNotNone(user)
            self.assertEqual(user.username, "alice")

            user_fallback = self._authenticate(
                id_token_payload={"sub": "456"},
                userinfo_payload={"username": "bob", "email": "bob@gmail.com"},
            )
            self.assertIsNotNone(user_fallback)
            self.assertEqual(user_fallback.username, "bob")

    def test_username_claim_creates_and_reuses_user(self):
        with override_settings(**_base_django_settings(OIDC_USERNAME_CLAIM="email")):
            userinfo = {
                "nickname": "ignored-nick",
                "username": "ignored-user",
                "email": "teacher@example.org",
                "name": "Ada Lovelace",
            }
            first_user = self._authenticate(
                id_token_payload={"sub": "123"},
                userinfo_payload=userinfo,
            )
            self.assertIsNotNone(first_user)
            self.assertEqual(first_user.username, "teacher@example.org")

            second_user = self._authenticate(
                id_token_payload={"sub": "123"},
                userinfo_payload=userinfo,
            )
            self.assertIsNotNone(second_user)
            self.assertEqual(second_user.pk, first_user.pk)
            self.assertEqual(
                FacilityUser.objects.filter(username="teacher@example.org").count(), 1
            )

    def test_allowed_domains_accepts_verified_matching_id_token(self):
        with override_settings(
            **_base_django_settings(
                OIDC_USERNAME_CLAIM="email",
                OIDC_ALLOWED_DOMAINS=["example.org"],
            )
        ):
            user = self._authenticate(
                id_token_payload={
                    "sub": "123",
                    "hd": "example.org",
                    "email_verified": True,
                },
                userinfo_payload={"email": "alice@example.org"},
            )
            self.assertIsNotNone(user)
            self.assertEqual(user.username, "alice@example.org")

    def test_allowed_domains_rejects_wrong_hd_even_if_user_exists(self):
        FacilityUser.objects.create_user(
            username="alice@other.org", password="password"
        )
        with override_settings(
            **_base_django_settings(
                OIDC_USERNAME_CLAIM="email",
                OIDC_ALLOWED_DOMAINS=["example.org"],
            )
        ):
            user = self._authenticate(
                id_token_payload={
                    "sub": "123",
                    "hd": "other.org",
                    "email_verified": True,
                },
                userinfo_payload={"email": "alice@other.org"},
            )
            self.assertIsNone(user)

            backend = OIDCKolibriAuthenticationBackend()
            with self.assertRaises(SuspiciousOperation):
                backend.get_or_create_user(
                    "access-token",
                    "id-token",
                    {"sub": "123", "hd": "other.org", "email_verified": True},
                )

    def test_allowed_domains_rejects_missing_hd(self):
        with override_settings(
            **_base_django_settings(
                OIDC_USERNAME_CLAIM="email",
                OIDC_ALLOWED_DOMAINS=["example.org"],
            )
        ):
            user = self._authenticate(
                id_token_payload={"sub": "123", "email_verified": True},
                userinfo_payload={"email": "alice@gmail.com"},
            )
            self.assertIsNone(user)

    def test_allowed_domains_rejects_unverified_email(self):
        with override_settings(
            **_base_django_settings(
                OIDC_USERNAME_CLAIM="email",
                OIDC_ALLOWED_DOMAINS=["example.org"],
            )
        ):
            user = self._authenticate(
                id_token_payload={
                    "sub": "123",
                    "hd": "example.org",
                    "email_verified": False,
                },
                userinfo_payload={"email": "alice@example.org"},
            )
            self.assertIsNone(user)

    def test_allowed_domains_ignores_userinfo_when_missing_from_id_token(self):
        with override_settings(
            **_base_django_settings(
                OIDC_USERNAME_CLAIM="email",
                OIDC_ALLOWED_DOMAINS=["example.org"],
            )
        ):
            user = self._authenticate(
                id_token_payload={"sub": "123"},
                userinfo_payload={
                    "email": "alice@example.org",
                    "hd": "example.org",
                    "email_verified": True,
                },
            )
            self.assertIsNone(user)
