import csv
import datetime as dt
import io
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from checkoutclock.catalog.models import ImportBatch, License, Title
from checkoutclock.catalog.services import ImportOptions, import_report
from checkoutclock.selection.models import Decision

pytestmark = pytest.mark.django_db

PAGES = [
    "insights:dashboard",
    "insights:forecast",
    "insights:licenses",
    "insights:value",
    "selection:queue",
    "selection:cart",
    "catalog:imports",
]


@pytest.fixture
def loaded(samples):
    today = dt.date.today()
    for name in (
        "overdrive_metered_titles.csv",
        "cloudlibrary_licenses.csv",
        "boundless_collection.tsv",
        "checkoutclock_template.csv",
    ):
        path = samples / name
        import_report(path.read_bytes(), path.name, ImportOptions(as_of=today - dt.timedelta(days=1)))


@pytest.mark.parametrize("name", PAGES)
def test_pages_require_login(client, name):
    response = client.get(reverse(name))
    assert response.status_code == 302
    assert response.url.startswith(reverse("login"))


@pytest.mark.parametrize("name", PAGES)
def test_pages_render_empty(auth_client, name):
    assert auth_client.get(reverse(name)).status_code == 200


@pytest.mark.parametrize("name", PAGES)
def test_pages_render_with_data(auth_client, loaded, name):
    response = auth_client.get(reverse(name))
    assert response.status_code == 200
    assert b"Checkoutclock" in response.content


def test_dashboard_shows_bars_and_chart(auth_client, loaded):
    html = auth_client.get(reverse("insights:dashboard")).content.decode()
    assert 'class="lbar' in html
    assert '<svg class="chart"' in html
    assert "data-tip=" in html


def test_license_filters_and_paging(auth_client, loaded):
    url = reverse("insights:licenses")
    for query in [
        "?q=lantern",
        "?vendor=overdrive&model=metered_checkouts",
        "?status=ended",
        "?status=all&sort=cpc",
        "?within=90&sort=title",
        "?page=999",
        "?within=abc",
        "?sort=vendor",
        "?sort=value",
    ]:
        assert auth_client.get(url + query).status_code == 200
    html = auth_client.get(url + "?q=9798000079195&status=all").content.decode()
    assert "The Lantern Orchard" in html


def test_forecast_csv(auth_client, loaded):
    response = auth_client.get(reverse("insights:forecast") + "?format=csv")
    assert response["Content-Type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(response.content.decode())))
    assert rows[0][:3] == ["due_on", "month", "kind"]
    assert auth_client.get(reverse("insights:forecast") + "?month=2027-01").status_code == 200
    assert auth_client.get(reverse("insights:forecast") + "?month=bogus").status_code == 200


def test_title_detail(auth_client, loaded):
    title = Title.objects.get(isbn="9798000079195")
    html = auth_client.get(reverse("catalog:title", args=[title.pk])).content.decode()
    assert "The Lantern Orchard" in html
    assert "OverDrive" in html and "cloudLibrary" in html
    assert auth_client.get(reverse("catalog:title", args=[999999])).status_code == 404


def test_title_without_licenses_is_404(auth_client):
    title = Title.objects.create(isbn="9780306406157", title="Orphan")
    assert auth_client.get(reverse("catalog:title", args=[title.pk])).status_code == 404


def test_quick_tag_json_and_clear(auth_client, loaded, user):
    title = Title.objects.get(isbn="9798000395950")
    url = reverse("selection:decide", args=[title.pk])
    response = auth_client.post(url, {"action": "renew"}, HTTP_ACCEPT="application/json")
    assert response.status_code == 200
    assert response.json()["action"] == "renew"
    decision = Decision.objects.get(title=title)
    assert decision.decided_by == user
    assert decision.quantity >= 1
    assert decision.vendor.slug == "overdrive"
    assert decision.unit_price == Decimal("75.00")

    response = auth_client.post(url, {"action": "let_go"}, HTTP_ACCEPT="application/json")
    assert Decision.objects.get(title=title).action == "let_go"

    bad = auth_client.post(url, {"action": "burn"}, HTTP_ACCEPT="application/json")
    assert bad.status_code == 400

    cleared = auth_client.post(reverse("selection:clear", args=[title.pk]), HTTP_ACCEPT="application/json")
    assert cleared.json()["action"] is None
    assert not Decision.objects.filter(title=title).exists()


def test_full_decision_form_and_safe_redirect(auth_client, loaded):
    title = Title.objects.get(isbn="9798000237571")
    url = reverse("selection:decide", args=[title.pk])
    response = auth_client.post(
        url,
        {
            "action": "renew",
            "quantity": "3",
            "unit_price": "61.00",
            "vendor": "",
            "note": "book club",
            "next": "https://evil.example/",
        },
    )
    assert response.status_code == 302
    assert response.url == reverse("selection:queue")
    decision = Decision.objects.get(title=title)
    assert (decision.quantity, decision.unit_price, decision.note) == (3, Decimal("61.00"), "book club")

    response = auth_client.post(url, {"action": "renew", "quantity": "0", "next": "/cart/"})
    assert response.status_code == 302
    assert response.url == reverse("catalog:title", args=[title.pk])
    response = auth_client.post(url, {"action": "renew", "quantity": "2", "next": "/cart/"})
    assert response.url == "/cart/"
    assert auth_client.get(url).status_code == 405


def test_cart_export_csv(auth_client, loaded):
    renew = Title.objects.get(isbn="9798000079195")
    gone = Title.objects.get(isbn="9798000158388")
    Decision.objects.create(title=renew, action="renew", quantity=2, unit_price=Decimal("50.00"))
    Decision.objects.create(title=gone, action="let_go")
    html = auth_client.get(reverse("selection:cart")).content.decode()
    assert "The Lantern Orchard" in html and "$100.00" in html

    response = auth_client.get(reverse("selection:export") + "?action=renew")
    assert "attachment" in response["Content-Disposition"]
    rows = list(csv.DictReader(io.StringIO(response.content.decode())))
    assert len(rows) == 1
    assert rows[0]["isbn"] == "9798000079195"
    assert (rows[0]["quantity"], rows[0]["unit_price"], rows[0]["line_total"]) == ("2", "50.00", "100.00")
    assert Decision.objects.get(title=renew).exported_at is not None

    everything = list(csv.DictReader(io.StringIO(auth_client.get(reverse("selection:export")).content.decode())))
    assert {r["action"] for r in everything} == {"Renew", "Let go"}
    vendor_only = auth_client.get(reverse("selection:export") + "?vendor=boundless&action=bogus")
    assert len(list(csv.DictReader(io.StringIO(vendor_only.content.decode())))) == 0


def test_upload_import(auth_client, samples):
    path = samples / "overdrive_metered_titles.csv"
    upload = SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")
    response = auth_client.post(reverse("catalog:imports"), {"file": upload, "importer": "", "date_order": "MDY"})
    batch = ImportBatch.objects.get()
    assert response.status_code == 302
    assert response.url == reverse("catalog:import_detail", args=[batch.pk])
    assert License.objects.count() == 6
    detail = auth_client.get(response.url).content.decode()
    assert "not a valid ISBN" in detail
    assert "Reserve ID" in detail


def test_upload_rejects_bad_files(auth_client):
    url = reverse("catalog:imports")
    exe = SimpleUploadedFile("report.exe", b"MZ", content_type="application/octet-stream")
    assert "Upload a .csv" in auth_client.post(url, {"file": exe, "date_order": "MDY"}).content.decode()
    junk = SimpleUploadedFile("junk.csv", b"Name,Amount\nx,1\n", content_type="text/csv")
    assert "ISBN and title" in auth_client.post(url, {"file": junk, "date_order": "MDY"}).content.decode()
    future = SimpleUploadedFile("f.csv", b"isbn,title\n9780306406157,A\n", content_type="text/csv")
    tomorrow = (dt.date.today() + dt.timedelta(days=2)).isoformat()
    html = auth_client.post(url, {"file": future, "date_order": "MDY", "as_of": tomorrow}).content.decode()
    assert "cannot be in the future" in html
    bad_rows = SimpleUploadedFile("b.csv", b"isbn,title\n123,A\n", content_type="text/csv")
    response = auth_client.post(url, {"file": bad_rows, "date_order": "MDY"}, follow=True)
    assert "Nothing was imported" in response.content.decode()
    assert not License.objects.exists()


def test_template_download(auth_client):
    response = auth_client.get(reverse("catalog:template"))
    assert response.content.decode().startswith("vendor,license_id,isbn,title")


def test_healthz_is_public(client):
    response = client.get(reverse("healthz"))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_login_page_and_logout(client, user):
    assert client.get(reverse("login")).status_code == 200
    assert (
        client.post(reverse("login"), {"username": "selector", "password": "a-long-test-password"}).status_code == 302
    )
    assert client.post(reverse("logout")).status_code == 302


def test_admin_pages(admin_client, loaded):
    for name in [
        "catalog_license",
        "catalog_title",
        "catalog_importbatch",
        "catalog_vendor",
        "selection_decision",
        "catalog_licensesnapshot",
    ]:
        assert admin_client.get(reverse(f"admin:{name}_changelist")).status_code == 200
