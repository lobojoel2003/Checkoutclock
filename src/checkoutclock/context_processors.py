from __future__ import annotations

from typing import Any

from django.conf import settings
from django.http import HttpRequest

from checkoutclock.build import build_info


def app(request: HttpRequest) -> dict[str, Any]:
    return {
        "build": build_info(),
        "library_name": settings.CHECKOUTCLOCK["LIBRARY_NAME"],
        "currency": settings.CHECKOUTCLOCK["CURRENCY"],
    }
