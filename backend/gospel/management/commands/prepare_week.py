from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from gospel.readings import prepare_week


class Command(BaseCommand):
    help = "Drafts the Monday to Sunday gospel messages. Never sends anything."

    def add_arguments(self, parser):
        parser.add_argument("--next", action="store_true", help="next week instead of this week")

    def handle(self, *args, next, **options):
        day = timezone.localdate() + timedelta(days=7 if next else 0)
        errors = prepare_week(day)
        if errors:
            raise CommandError("; ".join(f"{d}: {error}" for d, error in errors.items()))
        self.stdout.write("The week is ready for review.")
