import os

from django.conf import settings
from django.contrib.auth import password_validation
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from api.models import (
    ROLE_ADMIN,
    ROLE_ESTABLISHMENT,
    ROLE_SANITATION,
    ROLE_TOURISM,
    Resort,
    SanitaryEstablishment,
    UserProfile,
)


DEFAULT_USERS = [
    {
        "username": "tourism_admin",
        "first_name": "Tourism",
        "last_name": "Office",
        "role": ROLE_TOURISM,
        "is_staff": True,
    },
    {
        "username": "sanitation_admin",
        "first_name": "Sanitary",
        "last_name": "Section",
        "role": ROLE_SANITATION,
        "is_staff": True,
    },
    {
        "username": "sanitary_admin",
        "first_name": "Sanitary",
        "last_name": "Section",
        "role": ROLE_SANITATION,
        "is_staff": True,
    },
    {
        "username": "system_admin",
        "first_name": "System",
        "last_name": "Admin",
        "role": ROLE_ADMIN,
        "is_staff": True,
        "is_superuser": True,
    },
    {
        "username": "inspector_juan",
        "first_name": "Juan",
        "last_name": "Dela Cruz",
        "role": ROLE_SANITATION,
        "is_staff": True,
    },
    {
        "username": "inspector_maria",
        "first_name": "Maria",
        "last_name": "Santos",
        "role": ROLE_SANITATION,
        "is_staff": True,
    },
    {
        "username": "establishment_owner",
        "first_name": "Establishment",
        "last_name": "Owner",
        "role": ROLE_ESTABLISHMENT,
        "is_staff": False,
    },
    {
        "username": "resort_owner",
        "first_name": "Resort",
        "last_name": "Owner",
        "role": ROLE_ESTABLISHMENT,
        "is_staff": False,
    },
]


class Command(BaseCommand):
    help = "Create missing local demo accounts with explicitly supplied credentials."
    # Safety checks belong before any database-dependent system checks.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--local-demo", action="store_true",
            help="Authorize demo provisioning in a development SQLite database only.",
        )

    def handle(self, *args, **options):
        if options.get("local_demo") is not True:
            raise CommandError("Explicit --local-demo authorization is required.")
        if settings.DEBUG is not True or settings.DATABASE_ROUTERS or any(
            database.get("ENGINE") != "django.db.backends.sqlite3"
            for database in settings.DATABASES.values()
        ):
            raise CommandError("Demo provisioning requires development SQLite settings without database routers.")

        # Validate the entire batch before any database access, even on a rerun.
        credentials = {}
        for account in DEFAULT_USERS:
            username = account["username"]
            variable = "CAPSTONE_DEMO_PASSWORD_" + username.upper()
            password = os.environ.get(variable)
            if not password or not password.strip():
                raise CommandError(f"Required demo credential is missing: {variable}.")
            candidate = User(
                username=username, first_name=account["first_name"], last_name=account["last_name"],
            )
            try:
                password_validation.validate_password(password, user=candidate)
            except ValidationError:
                # Custom validators may include the supplied value in their messages.
                raise CommandError(f"Demo credential failed password validation: {variable}.") from None
            credentials[username] = password

        messages = []
        with transaction.atomic():
            for account in DEFAULT_USERS:
                username = account["username"]
                user, created = User.objects.get_or_create(
                    username=username,
                    defaults={
                        "first_name": account["first_name"],
                        "last_name": account["last_name"],
                        "is_staff": account.get("is_staff", False),
                        "is_superuser": account.get("is_superuser", False),
                    },
                )
                if not created:
                    messages.append(f"{username} already exists; skipped.")
                    continue

                user.set_password(credentials[username])
                user.save(update_fields=["password"])
                UserProfile.objects.create(user=user, role=account["role"])

                # Only unowned demo records may be linked; never take an existing owner's records.
                if username == "establishment_owner":
                    unowned = SanitaryEstablishment.objects.filter(user__isnull=True)
                    sample = unowned.filter(permit_number__gt="").first() or unowned.first()
                    if sample:
                        sample.user = user
                        sample.save(update_fields=["user"])
                if username == "resort_owner":
                    sample = Resort.objects.filter(user__isnull=True).first()
                    if sample:
                        sample.user = user
                        sample.save(update_fields=["user"])

                messages.append(f"{username} created with role {account['role']}.")

        for message in messages:
            self.stdout.write(self.style.SUCCESS(message))
