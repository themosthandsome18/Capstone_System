"""Owners' private tracking codes for the Establishment Portal.

A code looks like MBN-7KQ4-XP2M. The permit number is public (it is posted in
the shop); the tracking code is private, printed once on the Owner's Slip, and
only its HMAC-SHA256 is stored. The HMAC is keyed, so the stored digests are
useless without TRACKING_CODE_KEY, and deterministic, so a typed code is found
with one indexed lookup.
"""

import hashlib
import hmac
import logging
import re
import secrets
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from api.services.establishment_archive import PORTAL_CLOSED_MESSAGE, ensure_not_archived
from api.models import (
    PERMIT_STATUS_SUSPENDED,
    SANITARY_INSPECTION_RESULT_CHOICES,
    SANITARY_STATUS_VIOLATION,
    SanitaryEstablishment,
    SanitaryInspection,
)

logger = logging.getLogger(__name__)

# Digits and capitals without 0/O, 1/I and L, which are easy to misread.
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_PREFIX = "MBN"
BODY_LENGTH = 8

_BODY = re.compile(f"[{ALPHABET}]{{{BODY_LENGTH}}}")
_GENERATE_ATTEMPTS = 5


NOT_CONFIGURED_MESSAGE = (
    "Tracking codes are not configured on the server (TRACKING_CODE_KEY is not set)."
)

RENEWAL_NOTICE_DAYS = 60
REQUIREMENTS_NOT_INSPECTED = "No finalized inspection recorded yet."
REQUIREMENTS_NOT_CONFIGURED = "No requirements set yet"
# Owner-facing labels of an inspection result. Stored "violation" reads "Non-Compliant".
INSPECTION_RESULT_LABELS = {
    **dict(SANITARY_INSPECTION_RESULT_CHOICES),
    SANITARY_STATUS_VIOLATION: "Non-Compliant",
}


ENCRYPTION_NOT_CONFIGURED_MESSAGE = (
    "Tracking code encryption is not configured on the server "
    "(TRACKING_CODE_ENCRYPTION_KEY is missing or invalid)."
)


class TrackingCodeNotConfigured(Exception):
    """TRACKING_CODE_KEY is missing and DEBUG is off."""


class TrackingCodeEncryptionNotConfigured(Exception):
    """TRACKING_CODE_ENCRYPTION_KEY is missing or not a valid Fernet key list."""


class TrackingCodeUnreadable(Exception):
    """The stored copy cannot be decrypted with any configured key."""


def _encryption_cipher():
    """MultiFernet over TRACKING_CODE_ENCRYPTION_KEY (comma-separated; the first
    key encrypts). Read on every call, never at import, so a missing key never
    stops the site from starting. There is no plaintext fallback."""
    raw = getattr(settings, "TRACKING_CODE_ENCRYPTION_KEY", "") or ""
    keys = [part.strip() for part in str(raw).split(",")]
    if not raw.strip() or any(not key for key in keys):
        raise TrackingCodeEncryptionNotConfigured()
    try:
        return MultiFernet([Fernet(key) for key in keys])
    except (ValueError, TypeError):
        # Never echo the configured value.
        raise TrackingCodeEncryptionNotConfigured() from None


def encryption_configured():
    try:
        _encryption_cipher()
    except TrackingCodeEncryptionNotConfigured:
        return False
    return True


def encrypt_tracking_code(code):
    return _encryption_cipher().encrypt(code.encode("ascii")).decode("ascii")


def decrypt_tracking_code(token):
    cipher = _encryption_cipher()
    try:
        return cipher.decrypt(str(token).encode("ascii")).decode("ascii")
    except (InvalidToken, UnicodeError, ValueError):
        raise TrackingCodeUnreadable() from None


def tracking_code_key():
    """The HMAC key, SECRET_KEY under DEBUG only, or None when not configured."""
    key = getattr(settings, "TRACKING_CODE_KEY", "")
    if key:
        return key
    if settings.DEBUG:
        return settings.SECRET_KEY
    return None


def warn_if_tracking_code_key_missing():
    if not getattr(settings, "TRACKING_CODE_KEY", "") and not settings.DEBUG:
        logger.warning(
            "TRACKING_CODE_KEY is not set: owners' tracking codes cannot be "
            "issued or checked (those endpoints answer 503)."
        )


def new_tracking_code():
    body = "".join(secrets.choice(ALPHABET) for _ in range(BODY_LENGTH))
    return f"{CODE_PREFIX}-{body[:4]}-{body[4:]}"


def normalize_tracking_code(value):
    """The 8-character body of a typed code, or "" when it is not a code.

    Case, spaces and dashes do not matter, and the MBN prefix is optional.
    """
    text = re.sub(r"[\s-]+", "", str(value or "")).upper()
    if len(text) == len(CODE_PREFIX) + BODY_LENGTH and text.startswith(CODE_PREFIX):
        text = text[len(CODE_PREFIX):]
    return text if _BODY.fullmatch(text) else ""


def hash_tracking_code(body, key):
    return hmac.new(key.encode(), body.encode(), hashlib.sha256).hexdigest()


def find_establishment_by_code(typed):
    """The establishment whose current code this is, or None.

    A malformed or empty code is hashed and looked up like any other (it can
    never match), so every wrong code takes the same path. One indexed query.
    Raises TrackingCodeNotConfigured.
    """
    key = tracking_code_key()
    if key is None:
        raise TrackingCodeNotConfigured()
    digest = hash_tracking_code(normalize_tracking_code(typed), key)
    try:
        return SanitaryEstablishment.objects.select_related("business_type").get(
            tracking_code_hash=digest
        )
    except SanitaryEstablishment.DoesNotExist:
        return None


def owner_status_payload(establishment, today):
    """What the owner sees in the Establishment Portal, and nothing more.

    No owner, contact, address, location, remarks, inspections, inspectors or
    complaints. A past expiry date shows as "expired" whatever the stored
    permit_status (which is left unchanged).
    """
    expiry = establishment.permit_expiry_date
    days_left = (expiry - today).days if expiry else None
    is_expired = days_left is not None and days_left < 0

    if is_expired:
        permit_status, permit_status_label = "expired", "Expired"
    else:
        permit_status = establishment.permit_status
        permit_status_label = establishment.get_permit_status_display()

    renewal_notice = None
    if days_left == 0:
        renewal_notice = (
            "Your sanitary permit expires today. Please renew at the Sanitary Office."
        )
    elif days_left is not None and 0 < days_left <= RENEWAL_NOTICE_DAYS:
        plural = "s" if days_left != 1 else ""
        renewal_notice = (
            f"Your sanitary permit expires in {days_left} day{plural}. "
            "Please renew at the Sanitary Office."
        )

    if establishment.is_archived:
        return closed_owner_status_payload(establishment)

    requirements, requirements_note, inspection_result = owner_requirements_checklist(establishment)

    return {
        "business_name": establishment.business_name,
        "business_type": establishment.business_type.name,
        "barangay": establishment.barangay,
        "permit_number": establishment.permit_number.strip() or None,
        "permit_status": permit_status,
        "permit_status_label": permit_status_label,
        "permit_expiry_date": expiry.isoformat() if expiry else None,
        "days_left": days_left,
        "is_expired": is_expired,
        "renewal_notice": renewal_notice,
        "expired_notice": (
            "Your sanitary permit has expired. Please renew at the Sanitary Office."
            if is_expired
            else None
        ),
        "suspended_notice": (
            "Please contact the Sanitary Office."
            if establishment.permit_status == PERMIT_STATUS_SUSPENDED
            else None
        ),
        "requirements": requirements,
        "requirements_note": requirements_note,
        "inspection_result": inspection_result,
    }


def closed_owner_status_payload(establishment):
    """The portal answer for an archived (closed) establishment: the same keys the installed
    app reads, no permit validity, and the closed message. The installed app shows
    `suspended_notice` as an urgent notice and hides the result card when
    `inspection_result` is absent, so the message goes there too; `closed_notice` and
    `is_closed` are additive for newer apps."""
    return {
        "business_name": establishment.business_name,
        "business_type": establishment.business_type.name,
        "barangay": establishment.barangay,
        "permit_number": establishment.permit_number.strip() or None,
        "permit_status": "closed",
        "permit_status_label": "Closed",
        "permit_expiry_date": None,
        "days_left": None,
        "is_expired": False,
        "renewal_notice": None,
        "expired_notice": None,
        "suspended_notice": PORTAL_CLOSED_MESSAGE,
        "requirements": [],
        "requirements_note": PORTAL_CLOSED_MESSAGE,
        "is_closed": True,
        "closed_notice": PORTAL_CLOSED_MESSAGE,
    }


def portal_requirement_notes_from():
    """The moment from which requirement notes may reach the portal, or None.

    Read from the PORTAL_REQUIREMENT_NOTES_FROM setting: an ISO 8601 datetime WITH a
    timezone. Unset, empty, unreadable or without a timezone gives None, and the
    portal then shows no note at all (fail-safe). The value itself is never logged.
    """
    raw = getattr(settings, "PORTAL_REQUIREMENT_NOTES_FROM", "")
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        moment = datetime.fromisoformat(raw.strip())
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None or moment.utcoffset() is None:
        logger.warning("PORTAL_REQUIREMENT_NOTES_FROM is not an ISO 8601 datetime with a timezone; "
                       "requirement notes are hidden from the portal.")
        return None
    return moment


def owner_requirements_checklist(establishment):
    """Public projection only: legacy `submitted` now means inspected compliance.

    `submitted` is null for anything the current finalized inspection did not
    observe: every item when there is none, and a requirement added or renamed
    after it. Not observed is neutral, not a failed inspection. The result is
    that same inspection's server-computed status, never the permit.

    `note` (additive; older apps ignore it) is that inspection's per-requirement
    note, exact text, or null when not observed or empty. Owner decision: these
    notes are shown to the owner, but only for an inspection finalized at or after
    PORTAL_REQUIREMENT_NOTES_FROM (legacy rows without finalized_at never qualify;
    unset or invalid setting: no notes). Staff endpoints are unaffected. General findings, follow-up instructions,
    inspector, photos, internal IDs and provenance never leave the server here.
    """
    # Local import avoids coupling tracking-code startup checks to serializers.
    from .sanitation import build_requirement_state

    state = build_requirement_state(establishment, include_notes=True)
    inspected = state["base_inspection_id"] is not None
    finalized_at = None
    if inspected:
        status, day, finalized_at = SanitaryInspection.objects.filter(pk=state["base_inspection_id"]).values_list(
            "status_after_inspection", "inspection_date", "finalized_at").get()
    notes_from = portal_requirement_notes_from()
    show_notes = notes_from is not None and finalized_at is not None and finalized_at >= notes_from
    items = [{"name": row["name"],
              "submitted": row["is_complied"] if inspected and row["from_base"] else None,
              "note": row["note"] if show_notes and row["from_base"] else None}
             for row in state["requirements"]]
    note = (REQUIREMENTS_NOT_CONFIGURED if state["zero_requirements"] else
            REQUIREMENTS_NOT_INSPECTED if not inspected else None)
    result = None
    if inspected:
        # The same inspection the checklist came from (finalized rows are immutable).
        result = {"code": status, "label": INSPECTION_RESULT_LABELS.get(status, status),
                  "inspection_date": day.isoformat()}
    return items, note, result


def issue_tracking_code(establishment_id, user, require_encryption=False):
    """Give the establishment a new code and return (establishment, code).

    The old code stops working at once. The row is locked while it is
    replaced; if two staff print at the same moment, the last slip wins.
    The hash and the encrypted copy are written together in one transaction.
    Without a working encryption key the copy is cleared (the code is then not
    reprintable), unless require_encryption is set, which raises instead.
    Raises SanitaryEstablishment.DoesNotExist, TrackingCodeNotConfigured and
    TrackingCodeEncryptionNotConfigured.
    """
    key = tracking_code_key()
    if key is None:
        raise TrackingCodeNotConfigured()
    reprintable = encryption_configured()
    if require_encryption and not reprintable:
        raise TrackingCodeEncryptionNotConfigured()

    for _ in range(_GENERATE_ATTEMPTS):
        code = new_tracking_code()
        digest = hash_tracking_code(normalize_tracking_code(code), key)
        encrypted = encrypt_tracking_code(code) if reprintable else None
        try:
            with transaction.atomic():
                establishment = (
                    SanitaryEstablishment.objects.select_for_update()
                    .select_related("business_type")
                    .get(pk=establishment_id)
                )
                # No new code for an archived (closed) establishment: 409, nothing written.
                ensure_not_archived(establishment)
                establishment.tracking_code_hash = digest
                establishment.tracking_code_encrypted = encrypted
                establishment.tracking_code_issued_at = timezone.now()
                establishment.tracking_code_issued_by = user
                # Not updated_at: printing a slip does not edit the record.
                establishment.save(
                    update_fields=[
                        "tracking_code_hash",
                        "tracking_code_encrypted",
                        "tracking_code_issued_at",
                        "tracking_code_issued_by",
                    ]
                )
            return establishment, code
        except IntegrityError:
            # Another establishment already has this code; draw again.
            continue
    raise RuntimeError("Could not draw an unused tracking code.")


def reprintable_tracking_code(establishment):
    """The establishment's current code from its encrypted copy, or None when
    there is no copy or the copy does not match the current hash (a legacy or
    stale copy is never printed). Raises TrackingCodeNotConfigured,
    TrackingCodeEncryptionNotConfigured and TrackingCodeUnreadable."""
    key = tracking_code_key()
    if key is None:
        raise TrackingCodeNotConfigured()
    _encryption_cipher()  # a missing key is reported even when there is nothing to print
    if not establishment.tracking_code_encrypted or not establishment.tracking_code_hash:
        return None
    code = decrypt_tracking_code(establishment.tracking_code_encrypted)
    body = normalize_tracking_code(code)
    if not body or not hmac.compare_digest(hash_tracking_code(body, key), establishment.tracking_code_hash):
        return None
    return code
