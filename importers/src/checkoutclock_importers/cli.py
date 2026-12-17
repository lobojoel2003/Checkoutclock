"""``checkoutclock-import``: inspect and convert vendor reports from the command line."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from checkoutclock_importers import __version__
from checkoutclock_importers.base import COMMON_COLUMNS, Importer
from checkoutclock_importers.records import ImportResult, LicenseRecord
from checkoutclock_importers.registry import (
    DetectionError,
    available_importers,
    choose_importer,
    get_importer,
    rank_importers,
)
from checkoutclock_importers.tabular import UnreadableFileError
from checkoutclock_importers.vendors.generic import TEMPLATE_COLUMNS, TEMPLATE_EXAMPLE

RECORD_FIELDS = [*LicenseRecord.__dataclass_fields__, "checkouts_remaining"]


def _parse_map(pairs: Sequence[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for pair in pairs:
        field, sep, header = pair.partition("=")
        if not sep or not field or not header:
            raise argparse.ArgumentTypeError(f"--map expects field=Header, got '{pair}'")
        mapping[field.strip()] = header.strip()
    return mapping


def _build_importer(args: argparse.Namespace, data: bytes, name: str) -> Importer:
    options = {"column_map": _parse_map(args.map), "date_order": args.date_order, "currency": args.currency}
    if args.vendor:
        return get_importer(args.vendor)(**options)
    return choose_importer(rank_importers(data, name))(**options)


def cmd_vendors(_: argparse.Namespace) -> int:
    for slug, cls in sorted(available_importers().items()):
        print(f"{slug:<14} {cls.name:<24} {cls.description}")
    return 0


def cmd_template(args: argparse.Namespace) -> int:
    writer = csv.writer(sys.stdout)
    writer.writerow(TEMPLATE_COLUMNS)
    if not args.header_only:
        writer.writerow(TEMPLATE_EXAMPLE)
    return 0


def cmd_detect(args: argparse.Namespace) -> int:
    path = Path(args.file)
    ranked = rank_importers(path.read_bytes(), path.name)
    if not ranked:
        print("no importer found a header row with ISBN and title columns", file=sys.stderr)
        return 1
    for cls, score in ranked:
        print(f"{cls.slug:<14} {score:.2f}")
    return 0


def _print_issues(result: ImportResult) -> None:
    for issue in result.issues:
        print(issue, file=sys.stderr)


def cmd_parse(args: argparse.Namespace) -> int:
    path = Path(args.file)
    data = path.read_bytes()
    importer = _build_importer(args, data, path.name)
    result = importer.parse(data, path.name)
    _print_issues(result)
    out = sys.stdout
    if args.format == "json":
        json.dump([r.to_dict() for r in result.records], out, indent=2)
        out.write("\n")
    elif args.format == "csv":
        writer = csv.DictWriter(out, fieldnames=RECORD_FIELDS)
        writer.writeheader()
        for record in result.records:
            writer.writerow(record.to_dict())
    else:
        print(
            f"{importer.name}: {len(result.records)} licenses from {result.rows_read} rows "
            f"(header on row {result.header_row}); {len(result.errors)} errors, {len(result.warnings)} warnings"
        )
        for field, header in result.columns.items():
            print(f"  {field:<20} <- {header}")
    if args.strict and result.errors:
        return 2
    return 0 if result.records or not result.errors else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="checkoutclock-import",
        description="Read e-book vendor license reports into normalized license records.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("vendors", help="list available importers").set_defaults(func=cmd_vendors)

    template = sub.add_parser("template", help="print the Checkoutclock CSV template")
    template.add_argument("--header-only", action="store_true", help="omit the example row")
    template.set_defaults(func=cmd_template)

    detect = sub.add_parser("detect", help="score which vendor a report comes from")
    detect.add_argument("file")
    detect.set_defaults(func=cmd_detect)

    parse = sub.add_parser("parse", help="parse a report and print normalized records")
    parse.add_argument("file")
    parse.add_argument("--vendor", help="importer slug; detected when omitted")
    parse.add_argument("--format", choices=("summary", "json", "csv"), default="summary")
    parse.add_argument("--date-order", choices=("MDY", "DMY", "YMD"), default="MDY")
    parse.add_argument("--currency", help="currency for prices without a symbol (default USD)")
    parse.add_argument(
        "--map",
        action="append",
        default=[],
        metavar="FIELD=HEADER",
        help=f"force a column mapping; fields: {', '.join(COMMON_COLUMNS)}",
    )
    parse.add_argument("--strict", action="store_true", help="exit with status 2 if any row is rejected")
    parse.set_defaults(func=cmd_parse)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (DetectionError, UnreadableFileError, OSError, ValueError, argparse.ArgumentTypeError) as exc:
        print(f"checkoutclock-import: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. piped into `head`
        sys.stderr.close()
        return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
