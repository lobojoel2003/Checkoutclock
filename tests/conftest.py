from __future__ import annotations

import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from checkoutclock.catalog.models import ImportBatch, License, LicenseSnapshot, Title, Vendor
from checkoutclock.insights.warehouse import warehouse

SAMPLES = Path(__file__).resolve().parents[1] / "importers" / "src" / "checkoutclock_importers" / "samples"
AS_OF = dt.date(2026, 12, 1)


@pytest.fixture(autouse=True)
def _fresh_warehouse():
    warehouse.reset()
    yield
    warehouse.reset()


@pytest.fixture
def samples() -> Path:
    return SAMPLES


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user(username="selector", password="a-long-test-password")


@pytest.fixture
def auth_client(client, user):
    client.force_login(user)
    return client


class Factory:
    """Builds titles, licenses and snapshots for warehouse tests."""

    def __init__(self) -> None:
        self.vendor = Vendor.for_slug("overdrive")
        self.batch = ImportBatch.objects.create(
            vendor=self.vendor, importer="test", filename="test.csv", sha256="0" * 64, as_of=AS_OF
        )
        self._isbn = 9780000000000

    def title(self, name: str = "A Title", **kwargs: Any) -> Title:
        self._isbn += 10
        return Title.objects.create(isbn=str(self._isbn)[:13], title=name, **kwargs)

    def license(self, title: Title, **kwargs: Any) -> License:
        defaults: dict[str, Any] = {
            "vendor": self.vendor,
            "vendor_license_id": f"L{License.objects.count() + 1}",
            "model": "metered_time",
            "purchased_on": AS_OF - dt.timedelta(days=600),
            "expires_on": AS_OF + dt.timedelta(days=130),
            "term_months": 24,
            "checkouts_used": 0,
            "price": Decimal("50.00"),
        }
        defaults.update(kwargs)
        return License.objects.create(title=title, **defaults)

    def snapshot(self, lic: License, days_ago: int, used: int) -> LicenseSnapshot:
        return LicenseSnapshot.objects.create(
            license=lic, batch=self.batch, as_of=AS_OF - dt.timedelta(days=days_ago), checkouts_used=used
        )


@pytest.fixture
def make(db) -> Factory:
    return Factory()
