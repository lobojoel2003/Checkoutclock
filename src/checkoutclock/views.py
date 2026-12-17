from __future__ import annotations

from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from checkoutclock.build import build_info


@require_GET
@never_cache
def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness/readiness probe: version, build and whether the database answers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = "ok"
    except Exception:  # pragma: no cover - only when the database is down
        database = "unavailable"
    payload = {"status": "ok" if database == "ok" else "degraded", "database": database, **build_info().as_dict()}
    return JsonResponse(payload, status=200 if database == "ok" else 503)
