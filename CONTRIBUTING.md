# Contributing to Checkoutclock

Thanks for helping libraries spend less on licenses they do not need.

## Set up

```bash
git clone https://github.com/lobojoel2003/Checkoutclock.git && cd Checkoutclock
uv sync                                    # Python 3.11+
uv run checkoutclock migrate
uv run checkoutclock seed_demo --user demo --password demo
CHECKOUTCLOCK_DEBUG=1 uv run checkoutclock runserver
```

## Before opening a pull request

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run checkoutclock makemigrations --check --dry-run
```

- Add a line under **Unreleased** in `CHANGELOG.md` for anything a user would notice.
- Keep vendor-specific code in `importers/src/checkoutclock_importers/vendors/`.
- Report SQL belongs in `src/checkoutclock/insights/sql.py`; test new rules in
  `tests/test_warehouse.py` with a small, explicit scenario.

## Vendor reports

Most importer fixes are a missing header spelling. Add it to the vendor's
`extra_columns` (or to `COMMON_COLUMNS` in `base.py` if every vendor might use it)
with a test in `importers/tests/test_vendors.py`. Sample files must be
synthetic: never commit a real export, and never patron data.

## Licensing

Contributions to `importers/` are under Apache-2.0; everything else under
AGPL-3.0-or-later, matching the files you change.
