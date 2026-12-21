from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection

LOCK_ID = 7_304_112


class Command(BaseCommand):
    help = "Runs migrations one container at a time, so replicas can start together."

    def handle(self, *args, **options):
        postgres = connection.vendor == "postgresql"
        with connection.cursor() as cursor:
            if postgres:
                cursor.execute("SELECT pg_advisory_lock(%s)", [LOCK_ID])
            try:
                call_command("migrate", interactive=False)
                call_command("createcachetable")
            finally:
                if postgres:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])
