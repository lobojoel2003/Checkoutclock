<p align="center">
  <img src="docs/images/logo.svg" width="72" height="72" alt="Checkoutclock logo">
</p>

<h1 align="center">Checkoutclock</h1>

<p align="center">
  <strong>E-book license expiry and renewal forecasts for public libraries.</strong><br>
  Pull every vendor's license report into one place, see what runs out when, and decide what is worth buying again.
</p>

<p align="center">
  <a href="https://github.com/lobojoel2003/Checkoutclock/actions/workflows/ci.yml"><img src="https://github.com/lobojoel2003/Checkoutclock/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/lobojoel2003/Checkoutclock/releases/latest"><img src="https://img.shields.io/github/v/release/lobojoel2003/Checkoutclock?sort=semver" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776ab" alt="Python 3.11 to 3.13">
  <img src="https://img.shields.io/badge/django-5.2%20LTS-0c4b33" alt="Django 5.2 LTS">
  <img src="https://img.shields.io/badge/reports-DuckDB-fff000" alt="DuckDB">
  <a href="LICENSE"><img src="https://img.shields.io/badge/app-AGPL--3.0-blue" alt="App license AGPL-3.0"></a>
  <a href="importers/LICENSE"><img src="https://img.shields.io/badge/importers-Apache--2.0-blue" alt="Importers license Apache-2.0"></a>
</p>

<p align="center">
  <img src="docs/images/dashboard.png" alt="Checkoutclock overview: money needed in the next 12 months, licenses ending within 90 days, spend on licenses that expired without a checkout, a monthly renewal forecast and a list of licenses ending next drawn as shrinking bars" width="100%">
</p>

> Screenshots show synthetic demo data: every title, author and ISBN is invented.

## Contents

- [Why](#why)
- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [Importing vendor reports](#importing-vendor-reports)
- [How the forecast works](#how-the-forecast-works)
- [Configuration](#configuration)
- [Architecture](#architecture)
- [Development](#development)
- [Versions, builds and releases](#versions-builds-and-releases)
- [Limitations](#limitations)
- [License](#license)

## Why

Public libraries no longer own most of the e-books they buy. They rent them
under licenses that end after a set time or a set number of checkouts, then pay
again. A 2025 study found that 82.7% of the U.S. e-book titles in its sample
were offered to libraries only as metered licenses, at 2.66 times the cost of
print, and that keeping access means buying the same title "over and over"
while tracking titles across vendors costs staff time
([Computers in Libraries, July/August 2025](https://www.infotoday.com/cilmag/jul25/Blackwell-Halperin-Mason-Parker--Ebook-Availability-Licensing-and-Pricing-in-Canada-and-the-US-A-Follow-Up-Study.shtml)).

Existing tools each cover a slice. OverDrive emails weekly carts of its own
titles whose last copy expires within 30 days
([OverDrive](https://company.overdrive.com/?p=24047)): one vendor, one month.
The open tools from Canada's research library consortium track perpetual access
for academic libraries, not metered licenses
([CRKN](https://crkn-rcdr.ca/sites/default/files/2024-05/Belvadi-New%20open%20source%20tools%20for%20collections%20analysis.pdf)).

Checkoutclock puts every vendor's licenses on one clock, forecasts the next
twelve months of renewals in money, shows which licenses were poor value, and
turns the selector's decisions into a cart per vendor.

## What it does

### Every license is a bar that shrinks by date or by checkouts

Time-metered licenses shrink with the calendar; checkout-metered licenses
shrink with every checkout. Where a license has both limits, both tracks are
drawn and the one that runs out first is colored. Checkout-metered licenses get
a projected end date from the title's current checkout pace, measured between
your report imports.

<img src="docs/images/licenses.png" alt="Licenses list: each license as a bar with days or checkouts left, vendor, model, price, checkouts and cost per checkout" width="100%">

### A 12-month forecast of the money needed to keep what circulates

Each month shows what renewing circulating titles will cost, what moving low-use
titles to pay-per-use is expected to cost, and what is left to lapse. Licenses
that will run out again inside the window (a busy 26-checkout title, say) are
counted again. Hover or focus a month for the breakdown; every chart also has
a table view and a CSV download.

<img src="docs/images/forecast.png" alt="Forecast: stacked monthly columns of renewal and pay-per-use cost with a tooltip for March" width="100%">

### Cost per checkout, and licenses that expired unused

Every license's price divided by the checkouts it served, grouped into bands,
with licenses that expired without a single checkout called out, plus licenses
that used under a quarter of the checkouts paid for and active licenses still
idle past half their term.

<img src="docs/images/value.png" alt="Cost per checkout: spend on licenses that expired unused, distribution of ended licenses by cost per checkout, spend by license model and by vendor" width="100%">

### Renew, switch to pay-per-use, or let go

The review queue lists titles with copies ending in the next 90 days and titles
that lapsed recently while still in demand. Each gets a suggestion with its
reason (holds waiting, other copies cover demand, pay-per-use is cheaper at the
current pace, no checkouts...). Selectors tag each title in one click.

<img src="docs/images/review.png" alt="Review queue with holds, checkouts per year, copies left, a suggested action with its reason and Renew / Pay-per-use / Let go buttons" width="100%">

### A cart per vendor

Renewals are grouped by the vendor to buy from, with quantities, unit prices,
terms and line totals. Export one CSV per vendor (ISBN, the vendor's own title
ID, quantity, price) to load into the vendor's ordering tools; titles reported
as re-bought in a later import are marked ordered.

<img src="docs/images/cart.png" alt="Cart grouped by vendor with quantities, unit prices and line totals, plus export buttons" width="100%">

<details>
<summary>More screenshots: imports and dark mode</summary>

<img src="docs/images/imports.png" alt="Imports page with upload form, supported reports and import history" width="100%">
<img src="docs/images/dashboard-dark.png" alt="Overview in dark mode" width="100%">

</details>

## Quick start

### Docker (recommended)

```bash
docker compose up
```

Open http://localhost:8000 and sign in as `demo` / `demo`. The Compose file
loads synthetic demo data on first start. For real use, remove
`CHECKOUTCLOCK_SEED_DEMO` and the demo superuser from `compose.yaml` and set a
real `CHECKOUTCLOCK_SECRET_KEY`.

Or run the published image directly:

```bash
docker run -d --name checkoutclock -p 8000:8000 -v checkoutclock-data:/data \
  -e CHECKOUTCLOCK_SECRET_KEY="$(openssl rand -hex 32)" \
  -e CHECKOUTCLOCK_ALLOWED_HOSTS=localhost \
  -e DJANGO_SUPERUSER_USERNAME=admin -e DJANGO_SUPERUSER_PASSWORD='choose-a-password' \
  ghcr.io/lobojoel2003/checkoutclock:latest
```

The container migrates the database on start, creates the superuser named in
`DJANGO_SUPERUSER_*` once, serves on port 8000 with gunicorn and reports its
health at `/healthz`.

### Python

Download both wheels from the [latest release](https://github.com/lobojoel2003/Checkoutclock/releases/latest), then:

```bash
python -m venv .venv && . .venv/bin/activate
pip install checkoutclock_importers-*.whl checkoutclock-*.whl
export CHECKOUTCLOCK_DATA_DIR=./data CHECKOUTCLOCK_SECRET_KEY="$(openssl rand -hex 32)"
checkoutclock migrate
checkoutclock createsuperuser
checkoutclock seed_demo          # optional: synthetic demo data
gunicorn checkoutclock.wsgi --bind 127.0.0.1:8000
```

`checkoutclock` is Django's `manage.py`, installed as a command.

### From source

```bash
git clone https://github.com/lobojoel2003/Checkoutclock.git && cd Checkoutclock
uv sync
uv run checkoutclock migrate
uv run checkoutclock seed_demo --user demo --password demo
CHECKOUTCLOCK_DEBUG=1 uv run checkoutclock runserver
```

## Importing vendor reports

Export the license or title report from each vendor's admin site and upload it
on the **Imports** page. Import a fresh report every week or month: checkout
rates, and with them every projection, come from the change between report
dates. Re-importing a report for the same date replaces that day's figures;
nothing is deleted when a license is missing from a later report.

| Vendor | Recognized by | Reads |
| --- | --- | --- |
| OverDrive | Reserve ID, Lending model, Checkouts remaining | Marketplace title/license reports; lending terms such as `Metered by checkouts (26 checkouts)` |
| cloudLibrary | Loan Limit, Loans Used, Loans Remaining | Collection/license reports |
| Boundless | BTKey, Circs Allowed, Circs Used | Collection/license reports (Baker & Taylor) |
| Any vendor | `license_id`, `license_model`, `purchased_on`, ... | The Checkoutclock template ([download](importers/src/checkoutclock_importers/samples/checkoutclock_template.csv)) |

The importers find the header row below any title block, match column names
loosely, convert ISBN-10 to ISBN-13, read the common date, price and
lending-terms spellings, and list every rejected row with its spreadsheet row
number. See [docs/importers.md](docs/importers.md) for every column alias.

The importers are a separate, Apache-2.0 package with a command line tool, so
they can be used without the web app:

```bash
checkoutclock-import detect report.xlsx
checkoutclock-import parse report.csv --format json
checkoutclock-import parse report.csv --vendor boundless --date-order DMY --map expires_on="Valid Until"
```

## How the forecast works

All figures are computed in DuckDB from your imports (see
[`insights/sql.py`](src/checkoutclock/insights/sql.py)).

1. **Circulation pace.** For each license: checkouts gained between the first
   and last report inside the last 180 days. With less than four weeks of
   history, lifetime checkouts ÷ days since purchase.
2. **Projected end.** The earlier of the license's end date and the day its
   remaining checkouts run out at that pace.
3. **Demand.** A title's checkouts per year across all its licenses and vendors,
   plus its holds.
4. **Suggestion**, in order:

   | Situation | Suggestion |
   | --- | --- |
   | Holds waiting and no copy left, or 5+ holds per remaining copy | Renew |
   | The vendor reports no circulation | Needs review |
   | Remaining copies can serve the demand at 75% of a copy's yearly capacity (26 loans of 14 days) | Let go |
   | No checkouts | Let go |
   | Under 4 checkouts a year and a pay-per-use price is known | Switch to pay-per-use |
   | Under 4 checkouts a year | Let go |
   | Pay-per-use price below the new license's cost per expected checkout | Switch to pay-per-use |
   | Otherwise | Renew |

   Suggested quantity covers the demand and the holds ratio, net of copies that
   stay. A selector's tag always overrides the suggestion.
5. **Forecast.** Each metered license ending inside the next 12 months is
   renewed, switched or let go according to its title's plan; renewals are
   priced at the last price paid and repeat when a like-for-like license would
   run out again inside the window; pay-per-use is checkouts per year × price
   per checkout, spread over the months after the license ends.

Every threshold is a setting (below).

## Configuration

All settings are environment variables.

| Variable | Default | Meaning |
| --- | --- | --- |
| `CHECKOUTCLOCK_SECRET_KEY` | trial key | **Required for real use.** `checkoutclock check --deploy` fails without it. |
| `CHECKOUTCLOCK_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Host names the app answers to. |
| `CHECKOUTCLOCK_CSRF_TRUSTED_ORIGINS` | – | e.g. `https://licenses.example.org` behind a proxy. |
| `CHECKOUTCLOCK_DATABASE_URL` | SQLite in the data dir | e.g. `postgres://user:pass@host/db` (install the `postgres` extra). |
| `CHECKOUTCLOCK_DATA_DIR` | `./data` (`/data` in Docker) | SQLite database location. |
| `CHECKOUTCLOCK_HTTPS` | `false` | Secure cookies; set when served over TLS. |
| `CHECKOUTCLOCK_BEHIND_PROXY` | `false` | Trust `X-Forwarded-Proto` from the reverse proxy. |
| `CHECKOUTCLOCK_TIME_ZONE` | `UTC` | Library time zone. |
| `CHECKOUTCLOCK_LIBRARY_NAME` | – | Shown under the logo. |
| `CHECKOUTCLOCK_REVIEW_WINDOW_DAYS` | `90` | How far ahead the review queue looks. |
| `CHECKOUTCLOCK_FORECAST_MONTHS` | `12` | Forecast horizon. |
| `CHECKOUTCLOCK_RATE_WINDOW_DAYS` | `180` | Report history used to measure circulation pace. |
| `CHECKOUTCLOCK_MIN_ANNUAL_CHECKOUTS` | `4` | Below this a new metered license is not suggested. |
| `CHECKOUTCLOCK_LOAN_DAYS` | `14` | Loan period, for a copy's yearly capacity. |
| `CHECKOUTCLOCK_TARGET_UTILIZATION` | `0.75` | Share of capacity that counts as busy. |
| `CHECKOUTCLOCK_HOLDS_PER_COPY` | `5` | Holds ratio that triggers a renewal. |
| `CHECKOUTCLOCK_UNDERUSED_SHARE` | `0.25` | An ended license below this share of its checkouts is underused. |
| `CHECKOUTCLOCK_MAX_UPLOAD_MB` | `25` | Largest report accepted. |
| `CHECKOUTCLOCK_SEED_DEMO` | `0` | Docker only: load demo data when the database is empty. |
| `DJANGO_SUPERUSER_USERNAME` / `_PASSWORD` / `_EMAIL` | – | Docker only: create this superuser on first start. |

## Architecture

```mermaid
flowchart LR
  subgraph Vendors
    OD[OverDrive report]
    CL[cloudLibrary report]
    BL[Boundless report]
    GT[Template CSV]
  end
  subgraph importers["checkoutclock-importers (Apache-2.0)"]
    DET[Detect vendor<br/>find header row] --> MAP[Map columns<br/>parse ISBN, dates,<br/>prices, lending terms]
  end
  subgraph app["checkoutclock web app (AGPL-3.0)"]
    SVC[Import service] --> DB[(SQLite or<br/>PostgreSQL)]
    DB --> WH[(DuckDB in memory<br/>rebuilt on change)]
    WH --> UI[Overview · Licenses · Forecast<br/>Cost per checkout · Review · Cart]
    UI --> DEC[Decisions] --> DB
    UI --> CSV[Cart CSV per vendor]
  end
  OD & CL & BL & GT --> DET
  MAP --> SVC
```

- **The application database** (SQLite by default, PostgreSQL supported) is the
  system of record: vendors, titles keyed by ISBN-13, licenses, a checkout
  snapshot per license per report date, import batches and decisions.
- **DuckDB** holds an in-memory copy per process, loaded through a temporary
  CSV and rebuilt when a cheap fingerprint of the source tables changes. Views
  and SQL macros compute rates, projections, the policy, the forecast and the
  value flags; the shared policy macro keeps the queue and the forecast in step.
- **The UI** is server-rendered Django templates with SVG charts, a
  dependency-free script for tooltips and one-click tags, and light and dark
  themes. No external assets are loaded.

```
importers/                 checkoutclock-importers package (Apache-2.0)
  src/checkoutclock_importers/
    base.py                header search, column mapping, record building
    parsing.py             dates, money, counts, lending terms
    vendors/               OverDrive, cloudLibrary, Boundless, template
    samples/               synthetic sample reports
src/checkoutclock/         Django project (AGPL-3.0)
  catalog/                 vendors, titles, licenses, snapshots, imports
  insights/                DuckDB warehouse, SQL, reports, charts, views
  selection/               decisions, review queue, cart and export
  demo.py                  synthetic demo data generator
tests/                     app tests (pytest-django)
scripts/                   build stamping and release helpers
```

## Development

```bash
uv sync                                  # Python 3.11+; installs both packages editable
uv run pytest                            # 200+ tests, both packages
uv run pytest --cov                      # with coverage
uv run ruff check . && uv run ruff format --check .
uv run mypy                              # importers, strict
uv run checkoutclock makemigrations --check --dry-run
```

To run against PostgreSQL, `uv sync --extra postgres` and set
`CHECKOUTCLOCK_DATABASE_URL`. CI runs lint and types, the test suite on Python
3.11, 3.12 and 3.13 with SQLite and on PostgreSQL 17, builds and checks both
packages, installs the wheels into a clean environment, and builds and
smoke-tests the Docker image. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Versions, builds and releases

- **Versions** follow [Semantic Versioning](https://semver.org/). Both packages
  share one version (`__version__` in each package), the app pins the
  compatible importer range, and [CHANGELOG.md](CHANGELOG.md) has an entry for
  every release. `python scripts/release.py check` verifies all three agree.
- **Build numbers** are the GitHub Actions run number. CI writes them with the
  commit into the wheels and the image (`scripts/write_build_info.py`); the app
  shows `0.1.0 (build 42, 1a2b3c4)` in the sidebar and returns them from
  `/healthz`. Local builds show `(dev)`.
- **Tags** `vX.Y.Z` trigger the [release workflow](.github/workflows/release.yml):
  it checks the tag against the versions and changelog, runs the tests, builds
  wheels and sdists with `SHA256SUMS.txt` and `BUILD_INFO.json`, publishes the
  `linux/amd64` + `linux/arm64` image, and creates the GitHub release with the
  changelog section as notes.
- **Images** on `ghcr.io/lobojoel2003/checkoutclock`: `X.Y.Z`, `X.Y` and
  `latest` per release, `edge` and `sha-<commit>` from `main`.

To cut a release:

```bash
python scripts/release.py bump 0.2.0     # sets versions, pin and a CHANGELOG heading
uv lock && git commit -am "Release 0.2.0"
git tag -a v0.2.0 -m "Checkoutclock 0.2.0" && git push origin main v0.2.0
```

## Limitations

- Vendor column layouts change, and each library's account may export
  different report types. The importers match many spellings and let you map a
  column by hand, but check the "Columns matched" panel after your first import
  of each report and [open an issue](https://github.com/lobojoel2003/Checkoutclock/issues/new?template=vendor_report.yml)
  with the header row (never patron data) if something is missed.
- Projections use the pace measured from your own imports; a title that just
  arrived or just went viral needs a few report dates before its pace settles.
- Renewal prices are the last price paid; vendors change prices and terms.
- Checkoutclock reads title and license data only. It never needs patron data.

## License

- The web app (`src/checkoutclock`) is licensed under the
  [GNU Affero General Public License v3.0 or later](LICENSE).
- The importers (`importers/`) are licensed under the
  [Apache License 2.0](importers/LICENSE) so other tools can reuse them.

OverDrive, cloudLibrary, Boundless and other product names are trademarks of
their owners. Checkoutclock is an independent project, not affiliated with or
endorsed by any vendor; it only reads reports that libraries export themselves.
