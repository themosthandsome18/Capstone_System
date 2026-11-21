"""Give every establishment a new, permanent (reprintable) tracking code (SAN-25a).

Default is a DRY RUN that only prints counts. `--apply --yes` regenerates the
hash and the encrypted copy of EVERY establishment (there is no archived or
inactive establishment state), in batches, one transaction per batch. Every
old code and every printed slip stops working. Re-running regenerates again.
Codes are never printed; staff reprint them from the establishment record.
"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from api.models import ACTION_UPDATE, MODULE_SANITATION, ActivityLog, SanitaryEstablishment
from api.services.tracking_codes import (
    encrypt_tracking_code,
    encryption_configured,
    hash_tracking_code,
    new_tracking_code,
    normalize_tracking_code,
    tracking_code_key,
)

_DRAW_ATTEMPTS = 5


def database_allowed(databases, environ):
    """The SEC-NEW-2 boundary, repeated here: SQLite anywhere, PostgreSQL only
    inside a Render process (RENDER=true in the real process environment)."""
    on_render = environ.get("RENDER") == "true"
    for database in databases.values():
        engine = database.get("ENGINE")
        if engine == "django.db.backends.sqlite3":
            continue
        if engine == "django.db.backends.postgresql" and on_render:
            continue
        return False
    return True


class Command(BaseCommand):
    help = (
        "Regenerate every establishment's owner tracking code (hash + encrypted copy). "
        "Dry run by default; --apply --yes writes. Codes are never printed."
    )

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="Write the new codes.")
        parser.add_argument("--yes", action="store_true", help="Confirm that every old code stops working.")
        parser.add_argument("--batch-size", type=int, default=100)

    def handle(self, *args, **options):
        if not database_allowed(settings.DATABASES, os.environ):
            raise CommandError("Refusing to run: the database is not local SQLite and this is not a Render process.")
        if tracking_code_key() is None:
            raise CommandError("TRACKING_CODE_KEY is not configured; nothing was changed.")
        if not encryption_configured():
            raise CommandError("TRACKING_CODE_ENCRYPTION_KEY is missing or invalid; nothing was changed.")
        batch_size = options["batch_size"]
        if batch_size < 1:
            raise CommandError("--batch-size must be at least 1.")

        ids = list(SanitaryEstablishment.objects.order_by("pk").values_list("pk", flat=True))
        with_hash = SanitaryEstablishment.objects.exclude(tracking_code_hash=None).count()
        with_copy = SanitaryEstablishment.objects.exclude(tracking_code_encrypted=None).count()
        self.stdout.write(
            f"{len(ids)} establishment(s): {with_hash} with a current code, "
            f"{with_copy} already reprintable."
        )
        if not options["apply"]:
            self.stdout.write("DRY RUN: nothing was changed. Use --apply --yes to regenerate every code.")
            return
        if not options["yes"]:
            raise CommandError(
                "Regenerating replaces EVERY establishment's code: old codes and printed slips stop "
                "working, and running it again regenerates again. Add --yes to confirm."
            )

        self.stdout.write(
            f"WARNING: regenerating the tracking code of {len(ids)} establishment(s); "
            "every old code stops working now."
        )
        key = tracking_code_key()
        done = 0
        for start in range(0, len(ids), batch_size):
            batch = ids[start:start + batch_size]
            with transaction.atomic():
                now = timezone.now()
                for establishment in SanitaryEstablishment.objects.select_for_update().filter(pk__in=batch):
                    self._regenerate(establishment, key, now)
                    done += 1
            self.stdout.write(f"  {done}/{len(ids)} regenerated")

        label = f"Owner's tracking codes regenerated for {done} establishment(s) (management command)"
        ActivityLog.objects.create(
            user=None, module=MODULE_SANITATION, action=ACTION_UPDATE,
            record_type="SanitaryEstablishment", record_id="", record_label=label[:255],
        )
        self.stdout.write(f"Done: {done} establishment(s) regenerated. Reprint each Owner's Slip from its record.")

    def _regenerate(self, establishment, key, now):
        for _ in range(_DRAW_ATTEMPTS):
            code = new_tracking_code()
            establishment.tracking_code_hash = hash_tracking_code(normalize_tracking_code(code), key)
            establishment.tracking_code_encrypted = encrypt_tracking_code(code)
            establishment.tracking_code_issued_at = now
            establishment.tracking_code_issued_by = None
            try:
                with transaction.atomic():
                    establishment.save(update_fields=[
                        "tracking_code_hash", "tracking_code_encrypted",
                        "tracking_code_issued_at", "tracking_code_issued_by",
                    ])
                return
            except IntegrityError:
                continue  # another establishment holds this code; draw again
        raise CommandError(f"Could not draw an unused code for establishment {establishment.pk}; the batch was rolled back.")
