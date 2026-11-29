"""Who may manage which sanitation account (Staff / Inspector Accounts).

Office staff and field accounts share the role "sanitation", so every decision
here checks BOTH the actor and the target, using the profile's
``sanitation_account_type`` marker and, for heads, the auth group below.

- admin: a superuser or role "admin". Manages every sanitation account, may
  classify any of them, and is the only one who makes or unmakes a head.
- head: role "sanitation", type "office" AND a member of the Django auth group
  "Sanitation head" (both must hold; the group alone never counts). Manages
  office and field accounts, never a head (itself included) or an
  unclassified account; may move accounts between office and field types.
- manager: role "sanitation", type "office", not a head. Manages only field
  accounts, never office or unclassified accounts and never their own.
- read-only: role "sanitation" still unclassified. Exactly the access everyone
  in that role had before the marker existed: may read the list, no writes.
- none: everyone else, including field accounts.

The head group never holds permissions: it is a marker, not Django admin access.
No migration: the group lives in the existing auth tables.
"""
from django.contrib.auth.models import Group
from django.db import IntegrityError, transaction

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
ACCESS_HEAD = "head"
ACCESS_MANAGER = "manager"
ACCESS_READ_ONLY = "read_only"
ACCESS_NONE = "none"

HEAD_GROUP_NAME = "Sanitation head"

SANITATION_ACCOUNT_TYPES = tuple(value for value, _label in SANITATION_ACCOUNT_TYPE_CHOICES)
ACCOUNT_TYPE_LABELS = dict(SANITATION_ACCOUNT_TYPE_CHOICES)


def _profile_values(user):
    # Read the stored role without provisioning a profile on a denied request.
    return UserProfile.objects.filter(user=user).values_list("role", "sanitation_account_type").first()


def in_head_group(user_id):
    return Group.objects.filter(name=HEAD_GROUP_NAME, user__pk=user_id).exists()


def staff_access(user):
    """The actor's access, read from the database (never from cached objects)."""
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
        return ACCESS_HEAD if in_head_group(user.pk) else ACCESS_MANAGER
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


def is_head(user, head_ids=None):
    """Office type AND group membership. ``head_ids`` (ids in the group) saves a query per row."""
    if not is_office(user):
        return False
    return user.pk in head_ids if head_ids is not None else in_head_group(user.pk)


def head_group_member_ids(user_ids):
    return set(Group.objects.filter(name=HEAD_GROUP_NAME, user__pk__in=list(user_ids))
               .values_list("user__pk", flat=True))


def can_manage(access, actor, target, head_ids=None):
    """Whether ``actor`` (with ``access``) may change ``target``, a sanitation account."""
    if access == ACCESS_ADMIN:
        return True
    if target.pk == actor.pk:
        return False
    if access == ACCESS_HEAD:
        return is_field(target) or (is_office(target) and not is_head(target, head_ids))
    if access == ACCESS_MANAGER:
        return is_field(target)
    return False


def allowed_account_types(access):
    """The values ``access`` may assign to an account's type."""
    if access == ACCESS_ADMIN:
        return SANITATION_ACCOUNT_TYPES
    if access == ACCESS_HEAD:
        return (SANITATION_ACCOUNT_OFFICE, *SANITATION_FIELD_ACCOUNT_TYPES)
    if access == ACCESS_MANAGER:
        return SANITATION_FIELD_ACCOUNT_TYPES
    return ()


def head_group():
    """The head group, created on first use. Safe under concurrency: the name is
    unique, so a creator that loses the race gets IntegrityError (inside its own
    savepoint) and reads the winner's row."""
    group = Group.objects.filter(name=HEAD_GROUP_NAME).first()
    if group:
        return group
    try:
        with transaction.atomic():
            return Group.objects.create(name=HEAD_GROUP_NAME)
    except IntegrityError:
        return Group.objects.get(name=HEAD_GROUP_NAME)


def add_head(user):
    user.groups.add(head_group())


def remove_head(user):
    """Remove ``user`` from the head group. Returns whether it was a member."""
    through = user.groups.through
    deleted, _ = through.objects.filter(user_id=user.pk, group__name=HEAD_GROUP_NAME).delete()
    return bool(deleted)
