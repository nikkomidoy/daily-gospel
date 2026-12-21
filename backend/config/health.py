from django.db import connection
from django.http import HttpResponse


class HealthCheckMiddleware:
    """/healthz: the process is up. /readyz: it can also reach the database."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz":
            return HttpResponse("ok")
        if request.path == "/readyz":
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
            except Exception:  # noqa: BLE001 - any failure means not ready
                return HttpResponse("database unavailable", status=503)
            return HttpResponse("ok")
        return self.get_response(request)
