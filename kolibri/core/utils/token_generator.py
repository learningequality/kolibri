import time

from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.crypto import constant_time_compare
from django.utils.crypto import salted_hmac
from django.utils.http import base36_to_int
from django.utils.http import int_to_base36

TOKEN_EXPIRE_LIMIT = 900  # 15 minutes


class TokenGenerator:
    """
    Wraps django's PasswordResetTokenGenerator to make tokens for a user id that:
      - only need the user_id and timestamp, so we can calculate them
        before we have imported the remote user
      - expire after some seconds, instead of one day
    """

    def __init__(self):
        # Sign with the same secret, algorithm and salt as django's generator.
        self._generator = PasswordResetTokenGenerator()

    def _make_token_with_timestamp(self, user_id, timestamp):
        # Same token format as django's generator: "<base36 timestamp>-<hash>".
        hash_string = salted_hmac(
            self._generator.key_salt,
            f"{user_id}{timestamp}",
            secret=self._generator.secret,
            algorithm=self._generator.algorithm,
        ).hexdigest()[::2]
        return f"{int_to_base36(timestamp)}-{hash_string}"

    def make_token(self, user_id):
        """
        Returns a token that can be used for TOKEN_EXPIRE_LIMIT seconds
        """
        return self._make_token_with_timestamp(user_id, int(time.time()))

    def check_token(self, user_id, token):
        """
        Check that a token is valid within the expiration time window.
        """
        if not (user_id and token):
            return False
        # Parse the token
        try:
            ts_b36, _hash = token.split("-")
        except ValueError:
            return False

        try:
            ts = base36_to_int(ts_b36)
        except ValueError:
            return False

        # Check that the timestamp/uid has not been tampered with
        if not constant_time_compare(
            self._make_token_with_timestamp(user_id, ts), token
        ):
            return False

        # Check the timestamp is within limit
        return time.time() - ts <= TOKEN_EXPIRE_LIMIT
