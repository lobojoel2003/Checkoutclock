# checkoutclock-importers

Parsers that turn e-book vendor license reports into one normalized license
record. Part of [Checkoutclock](https://github.com/lobojoel2003/Checkoutclock);
usable on its own. Licensed under Apache-2.0.

```bash
pip install "checkoutclock-importers[xlsx]"
```

## What it does

Each vendor exports its license report with different column names, date
formats and ways of writing lending terms. The importers:

- find the header row even when the export starts with a title block,
- match columns by name (case, spacing and punctuation ignored),
- check every ISBN and convert ISBN-10 to ISBN-13,
- read dates (`2026-03-04`, `03/04/2026`, `4-Mar-2026`, `March 4, 2026`),
  prices (`$54.99`, `CA$ 1,054.99`, `54,99 €`) and counts (`1,204`, `unlimited`),
- turn lending terms such as `Metered by time and checkouts (24 months or 36 checkouts)`
  into a license model, a term in months and a checkout limit,
- fill in what the report leaves implicit (checkouts used from allowed − remaining,
  expiry from purchase date + term),
- report every problem with the spreadsheet row number, without stopping the import.

| Importer       | Reads                                                     |
| -------------- | --------------------------------------------------------- |
| `overdrive`    | OverDrive Marketplace title/license reports               |
| `cloudlibrary` | cloudLibrary collection/license reports                   |
| `boundless`    | Boundless (Baker & Taylor) collection/license reports     |
| `generic`      | The Checkoutclock CSV template, for any other vendor      |

Column layouts differ between report types and change over time. If a column
is not recognized, map it yourself (`column_map` in Python, `--map` on the
command line) and please open an issue with the header row so the alias can be
added.

## Python

```python
from checkoutclock_importers import detect_importer, get_importer

data = open("metered_titles.csv", "rb").read()
importer = detect_importer(data, "metered_titles.csv")  # or get_importer("overdrive")()
result = importer.parse(data, "metered_titles.csv")

for record in result.records:
    print(record.isbn, record.model.label, record.time_expires_on, record.checkouts_remaining)
for issue in result.issues:
    print(issue)  # "warning: row 14, column 'Expires': '31/31/2026' is not a valid date; left blank"
```

## Command line

```bash
checkoutclock-import vendors                       # list importers
checkoutclock-import detect report.xlsx            # which vendor is this?
checkoutclock-import parse report.csv              # summary of columns matched
checkoutclock-import parse report.csv --format json
checkoutclock-import parse report.csv --vendor boundless --date-order DMY --currency CAD
checkoutclock-import parse report.csv --map expires_on="Valid Until"
checkoutclock-import template > my-vendor.csv      # the generic template
```

## Adding a vendor

Subclass `Importer`, list the vendor's header spellings in `extra_columns`,
the headers that identify its reports in `signature`, and register the class
under the `checkoutclock.importers` entry point group:

```toml
[project.entry-points."checkoutclock.importers"]
myvendor = "my_package.importer:MyVendorImporter"
```
