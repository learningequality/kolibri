import logging
from uuid import uuid4

from mozilla_django_oidc.auth import OIDCAuthenticationBackend
from mozilla_django_oidc.auth import SuspiciousOperation

from kolibri.core.auth.errors import InvalidRoleKind

logger = logging.getLogger(__name__)


class OIDCKolibriAuthenticationBackend(OIDCAuthenticationBackend):
    def get_username(self, claim):
        username_claim = self.get_settings("OIDC_USERNAME_CLAIM", "")
        if username_claim:
            return claim.get(username_claim)
        username = claim.get(
            "nickname"
        )  # according to https://openid.net/specs/openid-connect-core-1_0.html#StandardClaims
        if not username:  # according to OLIP implementation
            username = claim.get("username")
        return username

    def get_or_create_user(self, access_token, id_token, payload):
        """Returns a User instance if 1 user is found. Creates a user if not found
        and configured to do so. Returns nothing if multiple users are matched."""
        # Check allowed domains against the verified ID token payload rather
        # than verify_claims(user_info), which only sees unverified userinfo data.
        allowed_domains = self.get_settings("OIDC_ALLOWED_DOMAINS", [])
        if allowed_domains:
            if (
                not isinstance(payload, dict)
                or payload.get("email_verified") is not True
            ):
                raise SuspiciousOperation("Email not verified in ID token")
            hosted_domain = payload.get("hd")
            if (
                not isinstance(hosted_domain, str)
                or hosted_domain.lower() not in allowed_domains
            ):
                raise SuspiciousOperation("ID token domain is not allowed")

        user_info = self.get_userinfo(access_token, id_token, payload)
        username = self.get_username(user_info)
        claims_verified = self.verify_claims(user_info)
        if not claims_verified:
            msg = "Claims verification failed"
            raise SuspiciousOperation(msg)

        # email based filtering
        users = self.filter_users_by_claims(user_info)

        if len(users) == 1:
            return self.update_user(users[0], user_info)
        if len(users) > 1:
            # In the rare case that two user accounts have the same email address,
            # bail. Randomly selecting one seems really wrong.
            msg = "Multiple users returned"
            raise SuspiciousOperation(msg)
        if self.get_settings("OIDC_CREATE_USER", True):
            return self.create_user(user_info)
        logger.debug(
            "Login failed: No user with username  %s found, and "
            "OIDC_CREATE_USER is False",
            username,
        )
        return None

    def verify_claims(self, claims):
        """Verify the provided claims to decide if authentication should be allowed."""
        # Verify claims required by default configuration
        scopes = self.get_settings("OIDC_RP_SCOPES", "openid profile")
        if "username" in scopes.split():
            return "username" in claims

        return True

    def filter_users_by_claims(self, claims):
        """Return all users matching the specified email."""
        username = self.get_username(claims)
        if not username:
            return self.UserModel.objects.none()
        return self.UserModel.objects.filter(username__iexact=username)

    def create_user(self, claims):
        """Return object for a newly created user account."""
        username = self.get_username(claims)
        full_name = claims.get("name", "")
        if not full_name:
            full_name = "{} {}".format(
                claims.get("given_name", ""), claims.get("family_name", "")
            )
        # not needed in Kolibri, email is not mandatory:
        email = claims.get("email", username)
        # Kolibri doesn't allow an empty password. This isn't going to be used:
        password = uuid4().hex
        # birthdate format is [ISO8601-2004] YYYY-MM-DD
        birthdate = claims.get("birthdate")
        birthdate = birthdate[:4] if birthdate else "NOT_SPECIFIED"
        gender = claims.get("gender", "NOT_SPECIFIED").upper()
        user = self.UserModel.objects.create_user(
            username,
            email=email,
            full_name=full_name,
            password=password,
            birth_year=birthdate,
            gender=gender,
        )

        # check if the user has assigned roles and assign them in such case
        roles = claims.get("roles", [])
        for role in roles:
            if role.lower() in ("admin", "coach"):
                try:
                    user.facility.add_role(user, role.lower())
                except InvalidRoleKind:
                    pass  # The role does not exist in Kolibri

        return user
