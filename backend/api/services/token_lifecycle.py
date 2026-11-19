"""Absolute token age and atomic revocation for ordinary runtime User.save().

Bulk updates, raw SQL, save_base/raw fixture writes and historical migration
models bypass this adapter and are not supported password-management paths.
"""
from datetime import timedelta
from contextlib import contextmanager
from functools import wraps

from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.db import DatabaseError, connections, router, transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import APIException, AuthenticationFailed


TOKEN_LIFETIME = timedelta(hours=24)
_UNSET = object()


class _StalePasswordCheck(Exception):
    pass


@contextmanager
def _password_check_snapshot(user):
    previous = user.__dict__.get("_token_checked_hash", _UNSET)
    user._token_checked_hash = user.password
    try:
        yield
    finally:
        if previous is _UNSET:
            user.__dict__.pop("_token_checked_hash", None)
        else:
            user._token_checked_hash = previous


class TokenStorageUnavailable(APIException):
    status_code = 503
    default_detail = "Session verification is temporarily unavailable. Please try again later."
    default_code = "session_unavailable"


def token_now():
    return timezone.now()


def token_is_expired(token, now=None):
    return token.created + TOKEN_LIFETIME <= (now if now is not None else token_now())


def _lock_user(using, pk):
    model = get_user_model()
    connection = connections[using]
    if connection.vendor == "sqlite":
        # SQLite has no SELECT FOR UPDATE: take its writer lock before reading.
        q = connection.ops.quote_name
        with connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {q(model._meta.db_table)} SET {q(model._meta.pk.column)} = "
                f"{q(model._meta.pk.column)} WHERE {q(model._meta.pk.column)} = %s", [pk],
            )
    return model._default_manager.using(using).select_for_update().filter(pk=pk).first()


def register_token_revocation():
    """Wrap the complete save, rather than leaving an autocommit signal gap.

    Django emits pre/post-save outside the single-table UPDATE transaction.
    An explicit adapter keeps the User row lock, hash write and token deletion
    in one transaction for API, admin forms and changepassword alike.
    """
    model = get_user_model()
    original_save = model.save
    if getattr(original_save, "_token_revocation_guard", False):
        return
    original_check = model.check_password
    original_async_check = model.acheck_password

    @wraps(original_check)
    def check_password(self, raw_password):
        with _password_check_snapshot(self):
            try:
                return original_check(self, raw_password)
            except _StalePasswordCheck:
                return False

    @wraps(original_async_check)
    async def acheck_password(self, raw_password):
        with _password_check_snapshot(self):
            try:
                return await original_async_check(self, raw_password)
            except _StalePasswordCheck:
                return False

    @wraps(original_save)
    def save_with_revocation(self, **kwargs):
        fields = kwargs.get("update_fields")
        if fields is not None:
            fields = kwargs["update_fields"] = frozenset(fields)
        if fields is not None and "password" not in fields:
            return original_save(self, **kwargs)
        using = kwargs.get("using") or router.db_for_write(model, instance=self)
        kwargs["using"] = using
        with transaction.atomic(using=using):
            previous = _lock_user(using, self.pk) if self.pk is not None else None
            checked_hash = self.__dict__.get("_token_checked_hash", _UNSET)
            if (previous is not None and checked_hash is not _UNSET
                    and not constant_time_compare(previous.password, checked_hash)):
                # Django's automatic hash upgrade must not overwrite a password
                # that changed after check_password read its original hash.
                raise _StalePasswordCheck()
            rehash = (
                checked_hash is not _UNSET and self._password is None
                and fields is not None and set(fields) == {"password"}
            )
            result = original_save(self, **kwargs)
            if previous is not None:
                persisted = model._default_manager.using(using).values_list("password", flat=True).get(pk=self.pk)
                if not rehash and not constant_time_compare(previous.password, persisted):
                    Token.objects.using(using).filter(user_id=self.pk).delete()
            return result

    save_with_revocation._token_revocation_guard = True
    model.save = save_with_revocation
    model.check_password = check_password
    model.acheck_password = acheck_password


def issue_token_for(user, *, record_login=False):
    """Serialize issuance with password saves; never trust an old auth snapshot.

    Only a cheap hash equality check runs under this row lock. Password hashing
    stays in Django authenticate(), outside SEC-NEW-3 admission locks.
    """
    model = get_user_model()
    using = router.db_for_write(model, instance=user)
    try:
        with transaction.atomic(using=using):
            current = _lock_user(using, user.pk)
            if (current is None or not current.is_active
                    or not constant_time_compare(current.password, user.password)):
                raise AuthenticationFailed("Credentials changed. Please sign in again.")
            if record_login:
                update_last_login(None, current)
            token, _ = Token.objects.using(using).get_or_create(user=current)
            if token_is_expired(token):
                token.delete(using=using)
                token = Token.objects.using(using).create(user=current)
            return current, token
    except DatabaseError:
        # A lost COMMIT acknowledgement must never disclose a credential.
        raise TokenStorageUnavailable() from None


def revoke_user_tokens(user):
    model = get_user_model()
    using = router.db_for_write(model, instance=user)
    try:
        with transaction.atomic(using=using):
            if _lock_user(using, user.pk) is not None:
                Token.objects.using(using).filter(user_id=user.pk).delete()
    except DatabaseError:
        raise TokenStorageUnavailable() from None
