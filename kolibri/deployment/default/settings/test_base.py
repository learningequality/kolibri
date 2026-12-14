from kolibri.deployment.default.settings import base
from kolibri.deployment.default.settings.base import _get_session_cookie_age
from kolibri.utils import conf


def test_get_session_cookie_age_zero_is_unlimited():
    assert _get_session_cookie_age(0) == 52560000


def test_get_session_cookie_age_preserves_configured_value():
    assert _get_session_cookie_age(1200) == 1200


def test_session_settings_wired_from_auto_logout_time():
    assert base.SESSION_EXPIRE_AT_BROWSER_CLOSE is False
    # Not hardcoded — derived from the AUTO_LOGOUT_TIME option.
    assert (
        _get_session_cookie_age(conf.OPTIONS["Deployment"]["AUTO_LOGOUT_TIME"])
        == base.SESSION_COOKIE_AGE
    )
