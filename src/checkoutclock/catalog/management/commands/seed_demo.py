"""``checkoutclock seed_demo``: load synthetic vendor reports so the app can be tried without real data."""

from __future__ import annotations

import random
from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from checkoutclock import demo
from checkoutclock.catalog.models import ImportBatch, License, Title, Vendor
from checkoutclock.catalog.services import ImportOptions, import_report
from checkoutclock.insights import reports
from checkoutclock.insights.warehouse import report_cursor
from checkoutclock.selection.models import Decision


class Command(BaseCommand):
    help = "Generate synthetic vendor reports (invented titles and ISBNs) and import them."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--titles", type=int, default=420, help="Number of titles to invent (default 420).")
        parser.add_argument("--seed", type=int, default=20261217, help="Random seed, for repeatable data.")
        parser.add_argument("--reports", type=int, default=13, help="Report dates, two weeks apart (default 13).")
        parser.add_argument("--decide", type=float, default=0.4, help="Share of the review queue to pre-decide.")
        parser.add_argument("--user", help="Also create this user (staff) if it does not exist.")
        parser.add_argument("--password", help="Password for --user.")
        parser.add_argument("--force", action="store_true", help="Delete existing licenses, titles and imports first.")
        parser.add_argument("--if-empty", action="store_true", help="Do nothing when licenses already exist.")

    def handle(self, *args: Any, **options: Any) -> None:
        if License.objects.exists():
            if options["if_empty"]:
                self.stdout.write("Licenses already exist; skipping demo data.")
                return
            if not options["force"]:
                raise CommandError("The database already has licenses. Use --force to replace them with demo data.")
            with transaction.atomic():
                Decision.objects.all().delete()
                License.objects.all().delete()
                Title.objects.all().delete()
                ImportBatch.objects.all().delete()
                Vendor.objects.all().delete()

        today = timezone.localdate()
        catalog = demo.generate(today, titles=options["titles"], seed=options["seed"])
        dates = demo.report_dates(today, count=options["reports"])
        for as_of in dates:
            for vendor, (pattern, writer) in demo.REPORTS.items():
                name = pattern.format(date=as_of.isoformat())
                batch = import_report(writer(catalog, as_of), name, ImportOptions(importer=vendor, as_of=as_of))
                if batch.status == ImportBatch.Status.FAILED:
                    raise CommandError(f"demo report {name} failed to import: {batch.issues[:3]}")
            self.stdout.write(f"  imported reports for {as_of}")

        decided = self._pre_decide(options["decide"], options["seed"])
        user_note = self._ensure_user(options.get("user"), options.get("password"))
        self.stdout.write(
            self.style.SUCCESS(
                f"Demo data ready: {Title.objects.count()} titles, {License.objects.count()} licenses, "
                f"{len(dates) * len(demo.REPORTS)} reports, {decided} decisions.{user_note}"
            )
        )

    def _pre_decide(self, share: float, seed: int) -> int:
        """Tag part of the queue with its suggestion, as selectors would, so the cart has content."""
        if share <= 0:
            return 0
        with report_cursor() as cur:
            rows = reports.queue(cur, reports.QueueFilters(state="open"))
        candidates = [r for r in rows if r["suggested_action"] in {"renew", "ppu", "let_go"}]
        chosen = random.Random(seed).sample(candidates, int(len(candidates) * share))
        vendors = {v.id: v for v in Vendor.objects.all()}
        Decision.objects.bulk_create(
            [
                Decision(
                    title_id=row["title_id"],
                    action=row["suggested_action"],
                    quantity=max(int(row["suggested_quantity"] or 1), 1),
                    vendor=vendors.get(row["renewal_vendor_id"]),
                    unit_price=row["renewal_price"],
                )
                for row in chosen
            ]
        )
        return len(chosen)

    def _ensure_user(self, username: str | None, password: str | None) -> str:
        if not username:
            return ""
        if not password:
            raise CommandError("--user needs --password.")
        model = get_user_model()
        if model.objects.filter(username=username).exists():
            return f" User '{username}' already exists."
        model.objects.create_user(username=username, password=password, is_staff=True)
        return f" Created user '{username}'."
