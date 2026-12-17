import json

from checkoutclock_importers import __version__
from checkoutclock_importers.cli import main


def test_vendors(capsys):
    assert main(["vendors"]) == 0
    out = capsys.readouterr().out
    assert "overdrive" in out and "boundless" in out


def test_template(capsys):
    assert main(["template"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert lines[0].startswith("vendor,license_id,isbn,title")
    assert len(lines) == 2
    assert main(["template", "--header-only"]) == 0
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def test_detect(samples, capsys):
    assert main(["detect", str(samples / "boundless_collection.tsv")]) == 0
    assert capsys.readouterr().out.splitlines()[0].startswith("boundless")


def test_parse_json(samples, capsys):
    assert main(["parse", str(samples / "cloudlibrary_licenses.csv"), "--format", "json"]) == 0
    captured = capsys.readouterr()
    records = json.loads(captured.out)
    assert len(records) == 4
    assert "row 6" in captured.err


def test_parse_csv_and_summary(samples, capsys):
    assert main(["parse", str(samples / "checkoutclock_template.csv"), "--format", "csv"]) == 0
    assert capsys.readouterr().out.startswith("vendor,license_id,isbn")
    assert main(["parse", str(samples / "overdrive_metered_titles.csv")]) == 0
    assert "OverDrive: 6 licenses from 7 rows" in capsys.readouterr().out


def test_parse_strict_fails_on_rejected_rows(samples):
    assert main(["parse", str(samples / "overdrive_metered_titles.csv"), "--strict"]) == 2


def test_parse_with_vendor_and_map(tmp_path, capsys):
    path = tmp_path / "custom.csv"
    path.write_text("ISBN,Title,Valid Until\n9780306406157,A Book,2027-05-01\n")
    code = main(["parse", str(path), "--vendor", "generic", "--map", "expires_on=Valid Until", "--format", "json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out)[0]["expires_on"] == "2027-05-01"


def test_errors_are_reported(tmp_path, capsys):
    assert main(["parse", str(tmp_path / "missing.csv")]) == 1
    path = tmp_path / "x.csv"
    path.write_text("Name,Amount\nx,1\n")
    assert main(["parse", str(path)]) == 1
    assert main(["parse", str(path), "--vendor", "nope"]) == 1
    assert main(["parse", str(path), "--map", "broken"]) == 1
    assert "checkoutclock-import:" in capsys.readouterr().err


def test_version(capsys):
    try:
        main(["--version"])
    except SystemExit as exit_:
        assert exit_.code == 0
    assert __version__ in capsys.readouterr().out
