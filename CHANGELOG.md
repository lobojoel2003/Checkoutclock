# Changelog

All notable changes to Checkoutclock are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). Both packages,
`checkoutclock` (the web app) and `checkoutclock-importers`, share one version
and one `vX.Y.Z` tag.

## [Unreleased]

## [0.1.1] - 2026-12-17

Maintenance release; the app and importers behave as in 0.1.0.

### Changed

- CI and release workflows run on newer GitHub Actions: `actions/checkout` v7,
  `actions/upload-artifact` v7, `actions/download-artifact` v8,
  `astral-sh/setup-uv` v7, `softprops/action-gh-release` v3 and the v4–v7 Docker
  actions ([#1](https://github.com/lobojoel2003/Checkoutclock/pull/1)).
- `scripts/release.py bump` also sets the Docker image's default version label
  and the changelog compare links; `check` verifies the Dockerfile version.

## [0.1.0] - 2026-12-17

First release.

### Added

- **Importers** (`checkoutclock-importers`, Apache-2.0) for OverDrive Marketplace,
  cloudLibrary and Boundless license reports, plus a CSV template for any other
  vendor. CSV, TSV and XLSX; header rows found below title blocks; ISBN-10 to
  ISBN-13; dates, prices and lending terms such as
  `Metered by time and checkouts (24 months or 36 checkouts)` parsed; every
  rejected row reported with its spreadsheet row number. Vendor detection from
  the header row, a `checkoutclock-import` command line tool and an entry-point
  group for third-party vendors.
- **Web app** (`checkoutclock`, AGPL-3.0-or-later) built on Django 5.2 LTS:
  - imports with history, per-row problems and the columns each report matched;
  - every license drawn as a bar that shrinks by date or by checkouts, with the
    binding limit highlighted and the end projected from the title's checkout pace;
  - a 12-month forecast of the money needed to keep titles that still circulate,
    counting licenses that will run out again inside the window;
  - a cost-per-checkout view that flags licenses that expired unused or underused;
  - a review queue that suggests renew, switch to pay-per-use or let go for each
    title, with the reason, and one-click tagging;
  - a cart grouped by vendor with CSV export per vendor and action.
- Reports computed in an in-memory DuckDB database rebuilt when the data changes.
- `checkoutclock seed_demo` for synthetic demo data (invented titles and ISBNs)
  loaded through the real importers.
- `/healthz` endpoint and version and build number in the footer.
- Docker image (`ghcr.io/lobojoel2003/checkoutclock`), Docker Compose file,
  CI on Python 3.11–3.13 with SQLite and PostgreSQL, and a tag-driven release
  workflow that publishes wheels, sdists and the image.

[Unreleased]: https://github.com/lobojoel2003/Checkoutclock/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/lobojoel2003/Checkoutclock/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/lobojoel2003/Checkoutclock/releases/tag/v0.1.0
