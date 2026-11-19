from django.core.management.base import BaseCommand, CommandError

from api.services.login_admission import StorageUnavailable, cleanup_expired


class Command(BaseCommand):
    help = "Delete a bounded batch of wholly expired login admission buckets."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=100)

    def handle(self, *args, **options):
        try:
            deleted = cleanup_expired(limit=options["limit"])
        except StorageUnavailable:
            raise CommandError("Login admission cleanup is unavailable.") from None
        self.stdout.write(f"Deleted {deleted} expired login admission buckets.")
