"""Who may manage which sanitation account (Staff / Inspector Accounts).

Office staff and field accounts share the role "sanitation", so every decision
here checks BOTH the actor and the target, using the profile's
``sanitation_account_type`` marker.

- admin: a superuser or role "admin". Manages every sanitation account and may
  classify any of them (including as office or unclassified).
- manager: role "sanitation" classified "office". Manages only field accounts,
  never office or unclassified accounts and never their own.
- read-only: role "sanitation" still unclassified. Exactly the access everyone
  in that role had before the marker existed: may read the list, no writes.
- none: everyone else, including field accounts.
"""
from api.models import (
    ROLE_ADMIN,
    ROLE_SANITATION,
    SANITATION_ACCOUNT_OFFICE,
    SANITATION_ACCOUNT_TYPE_CHOICES,
    SANITATION_ACCOUNT_UNCLASSIFIED,
    SANITATION_FIELD_ACCOUNT_TYPES,
    UserProfile,
)

ACCESS_ADMIN = "admin"
ACCESS_MANAGER = "manager"
ACCESS_READ_ONLY = "read_only"
ACCESS_NONE = "none"

SANITATION_ACCOUNT_TYPES = tuple(value for value, _label in SANITATION_ACCOUNT_TYPE_CHOICES)
ACCOUNT_TYPE_LABELS = dict(SANITATION_ACCOUNT_TYPE_CHOICES)


def _profile_values(user):
    # Read the stored role without provisioning a profile on a denied request.
    return UserProfile.objects.filter(user=user).values_list("role", "sanitation_account_type").first()


def staff_access(user):
    if not user or not user.is_authenticated:
        return ACCESS_NONE
    if user.is_superuser:
        return ACCESS_ADMIN
    values = _profile_values(user)
    if not values:
        return ACCESS_NONE
    role, account_type = values
    if role == ROLE_ADMIN:
        return ACCESS_ADMIN
    if role != ROLE_SANITATION:
        return ACCESS_NONE
    if account_type == SANITATION_ACCOUNT_OFFICE:
        return ACCESS_MANAGER
    if account_type == SANITATION_ACCOUNT_UNCLASSIFIED:
        return ACCESS_READ_ONLY
    # Field accounts, and any value that is not a known office marker, fail closed.
    return ACCESS_NONE


def account_type_of(user):
    profile = getattr(user, "profile", None)
    return getattr(profile, "sanitation_account_type", SANITATION_ACCOUNT_UNCLASSIFIED) or SANITATION_ACCOUNT_UNCLASSIFIED


def is_office(user):
    return account_type_of(user) == SANITATION_ACCOUNT_OFFICE


def is_field(user):
    return account_type_of(user) in SANITATION_FIELD_ACCOUNT_TYPES


def can_manage(access, actor, target):
    """Whether ``actor`` (with ``access``) may change ``target``, a sanitation account."""
    if access == ACCESS_ADMIN:
        return True
    if access == ACCESS_MANAGER:
        return target.pk != actor.pk and is_field(target)
    return False


def allowed_account_types(access):
    """The values ``access`` may assign to an account's type."""
    if access == ACCESS_ADMIN:
        return SANITATION_ACCOUNT_TYPES
    if access == ACCESS_MANAGER:
        return SANITATION_FIELD_ACCOUNT_TYPES
    return ()
