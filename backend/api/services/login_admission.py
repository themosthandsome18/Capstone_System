"""Transactional cross-process admission, without cache state or Python locks.

An active entry is a pending reservation or a finalized failure. Pending entries
lease capacity for 15 minutes; a failure starts its own 15-minute window.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
import re
import time
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections, transaction
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import APIException, Throttled

from api.models import LoginAdmissionBucket


WINDOW_SECONDS = 900
ACCOUNT_LIMIT = 5
IP_LIMIT = 30
AGGREGATE_LIMIT = 30
# Re-authentication (the actor's own password on staff set-password), per actor.
REAUTH_LIMIT = 5
# An internal capability, never a string supplied by the caller or a pretend IP.
RENDER_AGGREGATE = object()
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_WINDOW_US = WINDOW_SECONDS * 1_000_000
_ID = re.compile(r"[0-9a-f]{32}\Z")
_KEY = re.compile(r"[aigr]:[0-9a-f]{64}\Z")
_RETRYABLE = {"40001", "40P01", "55P03"}


class StorageUnavailable(APIException):
    status_code = 503
    default_detail = "Login is temporarily unavailable. Please try again later."
    default_code = "login_unavailable"
    wait = 1


class LoginThrottled(Throttled):
    def __init__(self, wait):
        super().__init__(wait=None, detail="Too many login attempts. Please try again later.")
        self.wait = max(1, math.ceil(wait))


class ReauthThrottled(Throttled):
    def __init__(self, wait):
        self.wait = max(1, math.ceil(wait))
        minutes = max(1, math.ceil(self.wait / 60))
        super().__init__(wait=None, detail=(
            "Too many incorrect password attempts. For your security, setting passwords is paused "
            f"for this account. Try again in {minutes} minute{'s' if minutes != 1 else ''}."
        ))
        self.wait = max(1, math.ceil(wait))


class ReauthUnavailable(APIException):
    status_code = 503
    default_detail = "Setting passwords is temporarily unavailable. Please try again later."
    default_code = "reauthentication_unavailable"


@dataclass(frozen=True)
class Reservation:
    id: str
    keys: tuple


def bucket_keys(username, client_ip):
    identity = ["alias", "sanitation-admin"] if username.lower() in {
        "sanitary_admin", "sanitation_admin",
    } else ["username", username]
    if client_ip is RENDER_AGGREGATE:
        source = ("g", "render-unverified-service-wide-v1")
    elif isinstance(client_ip, str) and client_ip:
        source = ("i", client_ip)
    else:
        raise StorageUnavailable()
    values = (("a", json.dumps(identity, ensure_ascii=True)), source)
    return tuple(sorted(
        scope + ":" + salted_hmac("login-admission-v1:" + scope, value, algorithm="sha256").hexdigest()
        for scope, value in values
    ))


def _database_now(connection):
    with connection.cursor() as cursor:
        if connection.vendor == "postgresql":
            cursor.execute("SELECT clock_timestamp()")
            return cursor.fetchone()[0]
        cursor.execute("SELECT STRFTIME('%Y-%m-%dT%H:%M:%fZ', 'now')")
        return datetime.fromisoformat(cursor.fetchone()[0].replace("Z", "+00:00"))


def _microseconds(now):
    delta = now - _EPOCH
    return delta.days * 86_400_000_000 + delta.seconds * 1_000_000 + delta.microseconds


def _limit(key):
    if not isinstance(key, str) or not _KEY.fullmatch(key):
        raise StorageUnavailable()
    return {"a": ACCOUNT_LIMIT, "i": IP_LIMIT, "g": AGGREGATE_LIMIT, "r": REAUTH_LIMIT}[key[0]]


def _active(bucket, now):
    entries = bucket.entries
    if type(entries) is not list or len(entries) > _limit(bucket.key):
        raise StorageUnavailable()
    ids = set()
    for entry in entries:
        if (type(entry) is not dict or set(entry) != {"id", "expires", "state"}
                or not isinstance(entry["id"], str) or not _ID.fullmatch(entry["id"])
                or entry["id"] in ids or type(entry["expires"]) is not int
                or not 0 < entry["expires"] <= _microseconds(now) + _WINDOW_US
                or entry["state"] not in {"pending", "failed"}):
            raise StorageUnavailable()
        ids.add(entry["id"])
    if entries and bucket.expires_at != _EPOCH + timedelta(microseconds=max(e["expires"] for e in entries)):
        raise StorageUnavailable()
    return [entry.copy() for entry in entries if entry["expires"] > _microseconds(now)]


def _save(bucket, entries, now, alias):
    bucket.entries = entries
    bucket.expires_at = (
        _EPOCH + timedelta(microseconds=max(entry["expires"] for entry in entries))
        if entries else now
    )
    bucket.save(using=alias, update_fields=["entries", "expires_at"])


def _sqlstate(error):
    cause = error
    while cause is not None:
        code = getattr(cause, "pgcode", None) or getattr(cause, "sqlstate", None)
        if code:
            return code
        cause = cause.__cause__
    return None


def _run(operation):
    """Retry only known aborted transactions, never an uncertain connection commit."""
    alias = DEFAULT_DB_ALIAS
    try:
        connection = connections[alias]
        if (settings.DATABASE_ROUTERS or not settings.USE_TZ
                or connection.vendor not in {"sqlite", "postgresql"}
                or connection.settings_dict.get("ATOMIC_REQUESTS")):
            raise StorageUnavailable()
        for attempt in range(2):
            try:
                # Refuse an enclosing application transaction: reserve must commit
                # before authentication. Django's TestCase wrapper is permitted.
                with transaction.atomic(using=alias, durable=True):
                    if connection.vendor == "postgresql":
                        with connection.cursor() as cursor:
                            cursor.execute("SET LOCAL lock_timeout = '500ms'")
                            cursor.execute("SET LOCAL statement_timeout = '2000ms'")
                    result = operation(connection, alias)
                # Returning only after __exit__ confirms commit, including for
                # callbacks that build a credential-bearing login response.
                return result
            except DatabaseError as error:
                if attempt == 0 and _sqlstate(error) in _RETRYABLE:
                    time.sleep(0.01)
                    continue
                raise StorageUnavailable() from None
    except (ImproperlyConfigured, RuntimeError, TypeError, ValueError, OverflowError):
        raise StorageUnavailable() from None


def _locked(connection, alias, keys, create):
    keys = tuple(sorted(keys))
    if len(keys) != 2 or len(set(keys)) != 2:
        raise StorageUnavailable()
    for key in keys:
        _limit(key)
    if not keys[0].startswith("a:") or not keys[1].startswith(("i:", "g:")):
        raise StorageUnavailable()
    if create:
        table = connection.ops.quote_name(LoginAdmissionBucket._meta.db_table)
        q = connection.ops.quote_name
        with connection.cursor() as cursor:
            for key in keys:
                # The write also establishes SQLite's writer lock BEFORE reading.
                cursor.execute(
                    f"INSERT INTO {table} ({q('key')}, {q('entries')}, {q('expires_at')}) "
                    "VALUES (%s, %s, %s) ON CONFLICT (key) DO NOTHING",
                    [key, "[]", connection.ops.adapt_datetimefield_value(_database_now(connection))],
                )
    rows = []
    for key in keys:
        row = LoginAdmissionBucket.objects.using(alias).select_for_update().filter(pk=key).first()
        if row is None:
            raise StorageUnavailable()
        rows.append(row)
    return rows


def cleanup_expired(limit=100):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise StorageUnavailable()

    def operation(connection, alias):
        now = _database_now(connection)
        if connection.vendor == "sqlite":
            # Acquire SQLite's writer lock before selecting any cleanup candidates.
            table = connection.ops.quote_name(LoginAdmissionBucket._meta.db_table)
            with connection.cursor() as cursor:
                cursor.execute(f"UPDATE {table} SET expires_at = expires_at WHERE 1 = 0")
        rows = LoginAdmissionBucket.objects.using(alias).filter(expires_at__lte=now).order_by("key")
        rows = rows.select_for_update(skip_locked=True) if connection.vendor == "postgresql" else rows
        deleted = 0
        for row in rows[:limit]:
            now = _database_now(connection)
            if not _active(row, now):
                row.delete(using=alias)
                deleted += 1
        return deleted

    return _run(operation)


def reserve(username, client_ip):
    cleanup_expired()
    reservation = Reservation(uuid4().hex, bucket_keys(username, client_ip))

    def operation(connection, alias):
        rows = _locked(connection, alias, reservation.keys, create=True)
        now = _database_now(connection)
        histories = [_active(row, now) for row in rows]
        waits = [
            (min(entry["expires"] for entry in entries) - _microseconds(now)) / 1_000_000
            for row, entries in zip(rows, histories) if len(entries) >= _limit(row.key)
        ]
        if waits:
            # Propagating out of atomic rolls back newly created empty buckets.
            raise LoginThrottled(max(waits))
        for row, entries in zip(rows, histories):
            entries.append({"id": reservation.id, "expires": _microseconds(now) + _WINDOW_US, "state": "pending"})
            _save(row, entries, now, alias)
        return reservation

    return _run(operation)


def reauth_key(user_id):
    """One bucket per acting account; the stored key never contains the raw id."""
    if type(user_id) is not int or user_id < 1:
        raise StorageUnavailable()
    return "r:" + salted_hmac("reauth-admission-v1:r", str(user_id), algorithm="sha256").hexdigest()


def _locked_single(connection, alias, key, create):
    if not isinstance(key, str) or not key.startswith("r:"):
        raise StorageUnavailable()
    _limit(key)
    if create:
        table = connection.ops.quote_name(LoginAdmissionBucket._meta.db_table)
        q = connection.ops.quote_name
        with connection.cursor() as cursor:
            # The write also establishes SQLite's writer lock BEFORE reading.
            cursor.execute(
                f"INSERT INTO {table} ({q('key')}, {q('entries')}, {q('expires_at')}) "
                "VALUES (%s, %s, %s) ON CONFLICT (key) DO NOTHING",
                [key, "[]", connection.ops.adapt_datetimefield_value(_database_now(connection))],
            )
    row = LoginAdmissionBucket.objects.using(alias).select_for_update().filter(pk=key).first()
    if row is None:
        raise StorageUnavailable()
    return row


def reserve_reauth(user_id):
    """Reserve one re-authentication attempt for ``user_id`` before checking the password.

    Pending and failed entries both count, so concurrent attempts cannot exceed
    REAUTH_LIMIT. At the limit this raises ReauthThrottled and the password is
    never checked. Storage problems raise ReauthUnavailable (generic 503)."""
    try:
        cleanup_expired()
        reservation = Reservation(uuid4().hex, (reauth_key(user_id),))

        def operation(connection, alias):
            row = _locked_single(connection, alias, reservation.keys[0], create=True)
            now = _database_now(connection)
            entries = _active(row, now)
            if len(entries) >= _limit(row.key):
                raise ReauthThrottled((min(entry["expires"] for entry in entries) - _microseconds(now)) / 1_000_000)
            entries.append({"id": reservation.id, "expires": _microseconds(now) + _WINDOW_US, "state": "pending"})
            _save(row, entries, now, alias)
            return reservation

        return _run(operation)
    except StorageUnavailable:
        raise ReauthUnavailable() from None


def finalize_reauth(reservation, success):
    """A correct password removes its reservation; a wrong one starts its own 15-minute window."""
    if (not isinstance(reservation, Reservation) or len(reservation.keys) != 1
            or not _ID.fullmatch(str(reservation.id)) or type(success) is not bool):
        raise ReauthUnavailable()

    def operation(connection, alias):
        row = _locked_single(connection, alias, reservation.keys[0], create=False)
        now = _database_now(connection)
        entries = _active(row, now)
        found = next((entry for entry in entries if entry["id"] == reservation.id), None)
        if found is None or found["state"] != "pending":
            raise StorageUnavailable()
        if success:
            entries.remove(found)
        else:
            found.update(state="failed", expires=_microseconds(now) + _WINDOW_US)
        _save(row, entries, now, alias)

    try:
        return _run(operation)
    except StorageUnavailable:
        raise ReauthUnavailable() from None


def finalize(reservation, success, on_success=None):
    if (not isinstance(reservation, Reservation) or not isinstance(reservation.id, str)
            or not _ID.fullmatch(reservation.id) or type(success) is not bool):
        raise StorageUnavailable()

    def operation(connection, alias):
        rows = _locked(connection, alias, reservation.keys, create=False)
        now = _database_now(connection)
        for row in rows:
            entries = _active(row, now)
            found = next((entry for entry in entries if entry["id"] == reservation.id), None)
            if found is None or found["state"] != "pending":
                raise StorageUnavailable()
            if success:
                entries.remove(found)
            else:
                found.update(state="failed", expires=_microseconds(now) + _WINDOW_US)
            _save(row, entries, now, alias)
        return on_success() if success and on_success is not None else None

    return _run(operation)
