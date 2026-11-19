"""DRF token authentication with the approved absolute 24-hour lifetime."""
from django.db import DatabaseError
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .services.token_lifecycle import TokenStorageUnavailable, token_is_expired


class ExpiringTokenAuthentication(TokenAuthentication):
    def authenticate_credentials(self, key):
        try:
            user, token = super().authenticate_credentials(key)
        except DatabaseError:
            raise TokenStorageUnavailable() from None
        if token_is_expired(token):
            # Do not mutate token rows on rejected requests. Successful password
            # reauthentication replaces an expired row under the User row lock.
            raise AuthenticationFailed("Your session expired. Please sign in again.")
        return user, token
