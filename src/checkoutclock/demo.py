"""Synthetic demo data, generated as real vendor reports and loaded through the importers.

Every title, author, publisher and ISBN here is invented. The generator
simulates three years of buying and circulation for a mid-sized library, then
writes one report per vendor every two weeks for the last six months, in each
vendor's own layout, and imports them in date order. The result exercises the
same code path a library's real exports take.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import math
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from checkoutclock_importers.isbn import isbn13_check_digit
from checkoutclock_importers.records import add_months

ADJECTIVES = """Quiet Hollow Silver Northern Paper Salt Glass Iron Lantern Winter Amber Copper Wild Bright Last
Little Distant Burning Patient Crooked Golden Hidden Broken Gentle Velvet Restless Hungry Borrowed
Sunken""".split()
NOUNS = """Orchard Harbor Ledger Signal River Garden Lighthouse Atlas Season Kingdom Cartographer Daughter
Engine Almanac Meadow Archive Island Library Paddock Comet Stair Promise Tide Keeper Letter Valley
Window Fire Map Bridge Summer Orchestra Ferry Clockmaker Quarry Lantern Forest""".split()
FIRST = """Mara Tobias Ines Pell Yusra Otto June Cass Lena Ada Ruth Wes Priya Greer Hal Nadia Eamon Lior Theo
Selin Imani Rafe Odile Kenji Aurelia Bram Femi Hollis Juno Matteo Noor Sunniva Tal Wren Zadie""".split()
LAST = """Ellison Renn Okafor Whitcombe Dale Fairweather Halvorsen Moreno Prasad Kerr Ambrose Taniguchi Vance
Mallory Boateng Ferro Kirsch Abend Lindqvist Achebe Duarte Novak Szabo Castellanos Brandt Iwu
Marlowe Quist Rahman Sorensen Thorne Vashti""".split()
PUBLISHERS = """Harbor Lane Press|Northfold Books|Copperline|Riverbend|Small Hours Press|Gullwing Editions|
Tidewater House|Meridian & Pike|Ashgrove|Lantern Street Books""".replace("\n", "").split("|")

VENDOR_ORDER = ("overdrive", "cloudlibrary", "boundless")


@dataclass
class DemoLicense:
    vendor: str
    key: str
    model: str
    purchased_on: dt.date
    term_months: int | None
    checkouts_allowed: int | None
    copies: int
    price: Decimal
    ppu_price: Decimal | None
    rate: float  # checkouts per day for this license
    ends_on: dt.date | None = None  # computed

    def used_on(self, day: dt.date, rng_offset: float) -> int:
        days = max((min(day, self.ends_on or day) - self.purchased_on).days, 0)
        used = int(self.rate * days + rng_offset)
        if self.checkouts_allowed is not None:
            used = min(used, self.checkouts_allowed)
        return max(used, 0)


@dataclass
class DemoTitle:
    isbn: str
    title: str
    author: str
    publisher: str
    media_format: str
    annual_demand: float
    holds: int
    vendor_ids: dict[str, str]
    licenses: list[DemoLicense] = field(default_factory=list)
    jitter: float = 0.0
    holds_vendor: str = "overdrive"

    def holds_at(self, vendor: str) -> int:
        """Holds sit with one vendor; the others report none."""
        return self.holds if vendor == self.holds_vendor else 0


def _isbn(rng: random.Random, used: set[str]) -> str:
    while True:
        first12 = "9798" + f"{rng.randrange(10**8):08d}"
        isbn = first12 + isbn13_check_digit(first12)
        if isbn not in used:
            used.add(isbn)
            return isbn


def _plural(noun: str) -> str:
    if noun.endswith("y") and noun[-2] not in "aeiou":
        return noun[:-1] + "ies"
    if noun.endswith(("s", "x", "ch", "sh")):
        return noun + "es"
    return noun + "s"


def _title_text(rng: random.Random) -> str:
    pattern = rng.randrange(6)
    adj, noun, noun2 = rng.choice(ADJECTIVES), rng.choice(NOUNS), rng.choice(NOUNS)
    if pattern == 0:
        return f"The {adj} {noun}"
    if pattern == 1:
        return f"{noun} of the {adj} {noun2}"
    if pattern == 2:
        article = "An" if noun[0] in "AEIOU" else "A"
        return f"{article} {noun} for {rng.choice(FIRST)}"
    if pattern == 3:
        return f"{rng.choice(FIRST)}'s {noun}"
    if pattern == 4:
        return f"The {noun2}'s {noun}"
    return f"{adj} {_plural(noun)}"


def _demand(rng: random.Random) -> float:
    roll = rng.random()
    if roll < 0.18:
        return rng.uniform(0, 0.6)
    if roll < 0.50:
        return rng.uniform(1, 6)
    if roll < 0.82:
        return rng.uniform(6, 22)
    return rng.uniform(22, 70)


def _terms(rng: random.Random, vendor: str, audio: bool) -> tuple[str, int | None, int | None, Decimal]:
    roll = rng.random()
    base = rng.uniform(45, 95) if audio else rng.uniform(24, 65)
    if vendor == "overdrive":
        options = [
            (0.42, "metered_checkouts", None, 26),
            (0.74, "metered_time", 24, None),
            (0.90, "metered_time_checkouts", 24, 36),
            (1.00, "perpetual", None, None),
        ]
    elif vendor == "cloudlibrary":
        options = [
            (0.6, "metered_time", 24, None),
            (0.85, "metered_checkouts", None, 26),
            (1.0, "perpetual", None, None),
        ]
    else:
        options = [
            (0.45, "metered_time", 24, None),
            (0.65, "metered_time", 12, None),
            (0.88, "metered_time_checkouts", 24, 36),
            (1.0, "perpetual", None, None),
        ]
    for threshold, model, term, allowed in options:
        if roll < threshold:
            if model == "perpetual":
                base *= 0.55
            elif term == 12:
                base *= 0.6
            return model, term, allowed, Decimal(f"{base:.2f}")
    raise AssertionError("unreachable")  # pragma: no cover


def _end(lic: DemoLicense) -> dt.date | None:
    if lic.model == "perpetual":
        return None
    ends: list[dt.date] = []
    if lic.term_months:
        ends.append(add_months(lic.purchased_on, lic.term_months))
    if lic.checkouts_allowed and lic.rate > 0:
        days = math.ceil(lic.checkouts_allowed / lic.rate)
        if days < 365 * 50:
            ends.append(lic.purchased_on + dt.timedelta(days=days))
    return min(ends) if ends else None


def generate(today: dt.date, titles: int = 420, seed: int = 20261217) -> list[DemoTitle]:
    rng = random.Random(seed)
    used_isbns: set[str] = set()
    catalog: list[DemoTitle] = []
    for index in range(titles):
        audio = rng.random() < 0.28
        demand = _demand(rng)
        vendors = [
            v for v in VENDOR_ORDER if rng.random() < {"overdrive": 0.8, "cloudlibrary": 0.35, "boundless": 0.3}[v]
        ]
        if not vendors:
            vendors = [rng.choice(VENDOR_ORDER)]
        title = DemoTitle(
            isbn=_isbn(rng, used_isbns),
            title=_title_text(rng),
            author=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            publisher=rng.choice(PUBLISHERS),
            media_format="Audiobook" if audio else "eBook",
            annual_demand=demand,
            holds=0,
            vendor_ids={
                "overdrive": f"{rng.getrandbits(32):08x}-{index:04d}-4c1d-9e2f-{rng.getrandbits(48):012x}",
                "cloudlibrary": f"cl-{100000 + index}",
                "boundless": f"00{rng.randrange(10**8):08d}",
            },
            jitter=rng.random(),
            holds_vendor=vendors[0],
        )
        share = demand / len(vendors) / 365
        for vendor in vendors:
            model, term, allowed, price = _terms(rng, vendor, audio)
            ppu = None
            if vendor == "overdrive" and rng.random() < 0.45:
                ppu = Decimal(f"{rng.choice([1.99, 2.49, 2.99, 3.49]):.2f}")
            elif vendor == "boundless" and rng.random() < 0.3:
                ppu = Decimal(f"{rng.choice([1.49, 1.99, 2.49]):.2f}")
            copies = 2 if demand > 30 and rng.random() < 0.5 else 1
            purchased = today - dt.timedelta(days=rng.randint(60, 1000))
            # Buy, run out, and (for titles still in demand) buy again, until today.
            while purchased <= today:
                lic = DemoLicense(
                    vendor=vendor,
                    key=f"{vendor[:2].upper()}-{index:04d}-{len(title.licenses):02d}",
                    model=model,
                    purchased_on=purchased,
                    term_months=term,
                    checkouts_allowed=allowed,
                    copies=copies,
                    price=price,
                    ppu_price=ppu,
                    rate=share * rng.uniform(0.7, 1.3),
                )
                lic.ends_on = _end(lic)
                title.licenses.append(lic)
                if lic.ends_on is None or lic.ends_on > today or demand < 7:
                    break
                purchased = lic.ends_on + dt.timedelta(days=rng.randint(3, 40))
        capacity = sum(lic.copies for lic in title.licenses if lic.ends_on is None or lic.ends_on > today) * 26
        if demand > capacity * 0.6:
            title.holds = int((demand - capacity * 0.6) / 2.5) + rng.randint(0, 3)
        elif demand > 12 and rng.random() < 0.3:
            title.holds = rng.randint(1, 3)
        catalog.append(title)
    return catalog


def _fmt_us(day: dt.date | None) -> str:
    return f"{day.month:02d}/{day.day:02d}/{day.year}" if day else ""


def _fmt_dmy(day: dt.date | None) -> str:
    return f"{day.day}-{day:%b}-{day.year}" if day else ""


def _visible(lic: DemoLicense, as_of: dt.date) -> bool:
    if lic.purchased_on > as_of:
        return False
    return lic.ends_on is None or lic.ends_on > as_of - dt.timedelta(days=540)


def overdrive_report(catalog: list[DemoTitle], as_of: dt.date) -> bytes:
    out = io.StringIO()
    out.write(f"Metered titles report\nLibrary,Demo Public Library (synthetic data)\nGenerated,{_fmt_us(as_of)}\n\n")
    writer = csv.writer(out)
    writer.writerow(
        [
            "Reserve ID",
            "Title",
            "Subtitle",
            "Creator",
            "Format",
            "Publisher",
            "ISBN",
            "Lending model",
            "Purchase date",
            "Expires",
            "Checkouts remaining",
            "Total checkouts",
            "Owned",
            "Holds",
            "Price",
            "CPC price",
        ]
    )
    labels = {
        "metered_checkouts": lambda lic: f"Metered by checkouts ({lic.checkouts_allowed} checkouts)",
        "metered_time": lambda lic: f"Metered by time ({lic.term_months} months)",
        "metered_time_checkouts": lambda lic: (
            f"Metered by time and checkouts ({lic.term_months} months or {lic.checkouts_allowed} checkouts)"
        ),
        "perpetual": lambda lic: "One copy/One user",
    }
    for title in catalog:
        for lic in title.licenses:
            if lic.vendor != "overdrive" or not _visible(lic, as_of):
                continue
            used = lic.used_on(as_of, title.jitter)
            remaining = "" if lic.checkouts_allowed is None else max(lic.checkouts_allowed - used, 0)
            expires = add_months(lic.purchased_on, lic.term_months) if lic.term_months else None
            writer.writerow(
                [
                    title.vendor_ids["overdrive"],
                    title.title,
                    "",
                    title.author,
                    title.media_format,
                    title.publisher,
                    title.isbn,
                    labels[lic.model](lic),
                    _fmt_us(lic.purchased_on),
                    _fmt_us(expires),
                    remaining,
                    used,
                    lic.copies,
                    title.holds_at("overdrive"),
                    f"${lic.price}",
                    f"${lic.ppu_price}" if lic.ppu_price else "",
                ]
            )
    return out.getvalue().encode("utf-8")


def cloudlibrary_report(catalog: list[DemoTitle], as_of: dt.date) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Item ID",
            "Title",
            "Author",
            "ISBN",
            "Format",
            "Publisher",
            "License Type",
            "Purchase Date",
            "Expiration Date",
            "Loan Limit",
            "Loans Used",
            "Loans Remaining",
            "Copies",
            "Price",
            "Holds",
        ]
    )
    for title in catalog:
        for lic in title.licenses:
            if lic.vendor != "cloudlibrary" or not _visible(lic, as_of):
                continue
            used = lic.used_on(as_of, title.jitter)
            kind = {
                "metered_time": f"{lic.term_months} months",
                "metered_checkouts": f"{lic.checkouts_allowed} loans",
                "perpetual": "Perpetual",
            }[lic.model]
            expires = add_months(lic.purchased_on, lic.term_months) if lic.term_months else None
            remaining = "" if lic.checkouts_allowed is None else max(lic.checkouts_allowed - used, 0)
            writer.writerow(
                [
                    title.vendor_ids["cloudlibrary"],
                    title.title,
                    title.author,
                    title.isbn,
                    title.media_format,
                    title.publisher,
                    kind,
                    lic.purchased_on.isoformat(),
                    expires.isoformat() if expires else "",
                    lic.checkouts_allowed or "",
                    used,
                    remaining,
                    lic.copies,
                    f"{lic.price}",
                    title.holds_at("cloudlibrary"),
                ]
            )
    return out.getvalue().encode("utf-8")


def boundless_report(catalog: list[DemoTitle], as_of: dt.date) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, delimiter="\t")
    writer.writerow(
        [
            "BTKey",
            "ISBN",
            "Title",
            "Author",
            "Format",
            "License Type",
            "Purchase Date",
            "License Expiration",
            "Circs Allowed",
            "Circs Used",
            "Circs Remaining",
            "Qty",
            "Unit Price",
            "PPU Price",
            "Holds",
        ]
    )
    for title in catalog:
        for lic in title.licenses:
            if lic.vendor != "boundless" or not _visible(lic, as_of):
                continue
            used = lic.used_on(as_of, title.jitter)
            kind = {
                "metered_time": f"{lic.term_months} months",
                "metered_time_checkouts": f"{lic.term_months} months or {lic.checkouts_allowed} circs",
                "perpetual": "OC/OU",
            }[lic.model]
            expires = add_months(lic.purchased_on, lic.term_months) if lic.term_months else None
            remaining = "" if lic.checkouts_allowed is None else max(lic.checkouts_allowed - used, 0)
            writer.writerow(
                [
                    title.vendor_ids["boundless"],
                    title.isbn,
                    title.title,
                    title.author,
                    title.media_format,
                    kind,
                    _fmt_dmy(lic.purchased_on),
                    _fmt_dmy(expires),
                    lic.checkouts_allowed or "",
                    used,
                    remaining,
                    lic.copies,
                    f"${lic.price}",
                    f"${lic.ppu_price}" if lic.ppu_price else "",
                    title.holds_at("boundless"),
                ]
            )
    return out.getvalue().encode("utf-8")


REPORTS: dict[str, tuple[str, Callable[[list[DemoTitle], dt.date], bytes]]] = {
    "overdrive": ("overdrive-metered-titles-{date}.csv", overdrive_report),
    "cloudlibrary": ("cloudlibrary-licenses-{date}.csv", cloudlibrary_report),
    "boundless": ("boundless-collection-{date}.tsv", boundless_report),
}


def report_dates(today: dt.date, count: int = 13, every_days: int = 14) -> list[dt.date]:
    return [today - dt.timedelta(days=every_days * k) for k in range(count - 1, -1, -1)]
