"""Invoices: PDF content, Hindi names, signed links, PDF failure (tracker INV-01/02/05/06)."""

import io
import time
from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.money import format_inr
from app.core.storage import StorageError, get_storage
from app.modules.invoices import service as invoices_service
from app.modules.invoices.models import Invoice
from app.modules.users.models import Role, User
from tests.factories import auth_headers, make_student
from tests.money_helpers import APRIL, JULY_15, fee_world, pay


def _pdf_bytes(invoice: Invoice) -> bytes:
    assert invoice.pdf_storage_key
    return get_storage().get(get_settings().s3_bucket_invoices, invoice.pdf_storage_key)


def test_inr_formatting() -> None:
    assert format_inr(12345600) == "₹1,23,456.00"
    assert format_inr(30000) == "₹300.00"
    assert format_inr(5) == "₹0.05"
    assert format_inr(1000000000) == "₹1,00,00,000.00"


def test_invoice_pdf_matches_the_payment(client: TestClient, db: Session, freeze_time) -> None:  # type: ignore[no-untyped-def]
    """INV-01: name, father, class, roll, period, lines, amount."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db,
        world.cast.school,
        world.cls,
        full_name="Aarav Sharma",
        father_name="Rakesh Sharma",
        subjects=[world.math, world.eng],
        join_date=APRIL,
    )
    sid = created.student.id
    client.post(f"/api/v1/students/{sid}/dues/generate-from-join", headers=world.hm)
    body = pay(client, world, sid, 1000).json()
    invoice_id = body["invoice"]["id"]
    # Rendered by a background task after the response (TestClient runs it before returning).
    assert (
        client.get(f"/api/v1/invoices/{invoice_id}", headers=world.hm).json()["pdf_ready"] is True
    )

    invoice = db.scalar(select(Invoice).where(Invoice.id == body["invoice"]["id"]))
    assert invoice is not None
    text = " ".join(
        page.extract_text() for page in PdfReader(io.BytesIO(_pdf_bytes(invoice))).pages
    )
    for expected in (
        "SVS/2026-27/000001",
        "Aarav Sharma",
        "Rakesh Sharma",
        "6-A",
        "April 2026 to May 2026",
        "Mathematics",
        "English",
        "₹1,000.00",
        "HM SVS",
    ):
        assert expected in text, expected
    assert (
        invoice.pdf_storage_key
        == f"schools/{world.cast.school.id}/invoices/2026-27/SVS-2026-27-000001.pdf"
    )


def test_hindi_name_renders_with_the_devanagari_font(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """INV-02 (automated part; the visual check stays manual)."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db,
        world.cast.school,
        world.cls,
        full_name="आरव शर्मा",
        father_name="राकेश शर्मा",
        subjects=[world.math],
        join_date=date(2026, 7, 1),
    )
    body = pay(client, world, created.student.id, 300).json()
    invoice = db.scalar(select(Invoice).where(Invoice.id == body["invoice"]["id"]))
    assert invoice is not None
    reader = PdfReader(io.BytesIO(_pdf_bytes(invoice)))
    fonts = {
        str(ref.get_object().get("/BaseFont"))
        for page in reader.pages
        for ref in page["/Resources"].get("/Font", {}).values()
    }
    # The bundled Devanagari font is embedded (no tofu boxes from a missing system font).
    assert any("Noto-Sans-Devanagari" in name for name in fonts), fonts
    assert "आरव" in reader.pages[0].extract_text()


def test_signed_link_is_short_lived_and_scoped(
    client: TestClient, db: Session, freeze_time
) -> None:  # type: ignore[no-untyped-def]
    """INV-05 + access control: 5-minute URL; another family gets 404."""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    other = make_student(
        db, world.cast.school, world.cls, full_name="Other Kid", subjects=[world.math]
    )
    invoice_id = pay(client, world, created.student.id, 300).json()["invoice"]["id"]

    login = db.scalar(
        select(User).where(User.phone == created.login_phone, User.role == Role.STUDENT)
    )
    other_login = db.scalar(
        select(User).where(User.phone == other.login_phone, User.role == Role.STUDENT)
    )
    assert login is not None
    assert other_login is not None
    login.must_change_secret = other_login.must_change_secret = False
    db.commit()

    link = client.get(f"/api/v1/invoices/{invoice_id}/link", headers=auth_headers(login))
    assert link.status_code == 200, link.text
    assert link.json()["expires_in"] == 300
    assert "X-Amz-Expires=300" in link.json()["url"]
    fetched = httpx.get(link.json()["url"], timeout=10)
    assert fetched.status_code == 200
    assert fetched.content.startswith(b"%PDF")
    download = client.get(
        f"/api/v1/invoices/{invoice_id}/link",
        params={"download": True},
        headers=auth_headers(login),
    )
    assert (
        "attachment" in httpx.get(download.json()["url"], timeout=10).headers["content-disposition"]
    )

    assert (
        client.get(
            f"/api/v1/invoices/{invoice_id}/link", headers=auth_headers(other_login)
        ).status_code
        == 404
    )

    invoice = db.scalar(select(Invoice).where(Invoice.id == invoice_id))
    assert invoice is not None
    short = get_storage().signed_url(
        get_settings().s3_bucket_invoices, invoice.pdf_storage_key or "", expires=1
    )
    time.sleep(2)
    assert httpx.get(short, timeout=10).status_code == 403


class _BrokenStorage:
    def put(self, *_: object, **__: object) -> None:
        raise StorageError("storage down")

    def get(self, *_: object, **__: object) -> bytes:
        raise StorageError("storage down")


def test_pdf_failure_keeps_the_payment_and_regenerate_fixes_it(
    client: TestClient, db: Session, freeze_time, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    """INV-06"""
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    real = invoices_service.get_storage
    monkeypatch.setattr(invoices_service, "get_storage", lambda: _BrokenStorage())

    body = pay(client, world, created.student.id, 300)
    assert body.status_code == 201
    assert body.json()["invoice"]["pdf_ready"] is False
    invoice_id = body.json()["invoice"]["id"]
    pending = client.get(f"/api/v1/invoices/{invoice_id}/link", headers=world.hm)
    assert pending.status_code == 409
    assert pending.json()["error"]["code"] == "PDF_PENDING"

    monkeypatch.setattr(invoices_service, "get_storage", real)
    regenerated = client.post(f"/api/v1/invoices/{invoice_id}/regenerate", headers=world.hm)
    assert regenerated.json()["pdf_ready"] is True
    assert client.get(f"/api/v1/invoices/{invoice_id}/link", headers=world.hm).status_code == 200


def test_keepalive_retries_pending_pdfs(
    client: TestClient, db: Session, freeze_time, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    freeze_time(JULY_15)
    world = fee_world(db)
    created = make_student(
        db, world.cast.school, world.cls, subjects=[world.math], join_date=date(2026, 7, 1)
    )
    real = invoices_service.get_storage
    monkeypatch.setattr(invoices_service, "get_storage", lambda: _BrokenStorage())
    invoice_id = pay(client, world, created.student.id, 300).json()["invoice"]["id"]
    monkeypatch.setattr(invoices_service, "get_storage", real)

    result = client.post(
        "/api/v1/internal/jobs/keepalive", headers={"X-Job-Token": "dev-only-job-token"}
    )
    assert result.status_code == 200
    assert result.json()["schools"] == [{"school_code": "SVS", "count": 1}]
    assert (
        client.get(f"/api/v1/invoices/{invoice_id}", headers=world.hm).json()["pdf_ready"] is True
    )


def test_logo_upload_checks_the_file_type(client: TestClient, db: Session) -> None:
    world = fee_world(db)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    ok = client.post(
        "/api/v1/settings/logo", files={"file": ("logo.png", png, "image/png")}, headers=world.hm
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["logo_path"].endswith(".png")
    fake = client.post(
        "/api/v1/settings/logo",
        files={"file": ("logo.png", b"MZ\x90\x00 not an image", "image/png")},
        headers=world.hm,
    )
    assert fake.status_code == 422
    assert fake.json()["error"]["code"] == "FILE_TYPE_NOT_ALLOWED"


def test_logo_is_shown_to_every_role_and_can_be_removed(client: TestClient, db: Session) -> None:
    world = fee_world(db)
    teacher = world.cast.headers(Role.TEACHER)
    assert client.get("/api/v1/me", headers=teacher).json()["school_logo"] is None
    assert client.get("/api/v1/school/logo", headers=teacher).status_code == 404

    png = b"\x89PNG\r\n\x1a\n" + b"1" * 64
    client.post(
        "/api/v1/settings/logo", files={"file": ("a.png", png, "image/png")}, headers=world.hm
    )
    version = client.get("/api/v1/me", headers=teacher).json()["school_logo"]
    assert version
    assert version.endswith(".png")
    logo = client.get("/api/v1/school/logo", params={"v": version}, headers=teacher)
    assert logo.status_code == 200
    assert logo.content == png
    assert logo.headers["content-type"] == "image/png"
    assert "immutable" in logo.headers["cache-control"]
    stale = client.get("/api/v1/school/logo", params={"v": "old.png"}, headers=teacher)
    assert stale.headers["cache-control"] == "private, no-cache"

    # A new upload changes the version, so cached copies of the old logo aren't reused.
    client.post(
        "/api/v1/settings/logo", files={"file": ("b.png", png, "image/png")}, headers=world.hm
    )
    assert client.get("/api/v1/me", headers=teacher).json()["school_logo"] != version

    removed = client.delete("/api/v1/settings/logo", headers=world.hm)
    assert removed.status_code == 200
    assert removed.json()["logo_path"] is None
    assert client.get("/api/v1/me", headers=teacher).json()["school_logo"] is None
    assert client.get("/api/v1/school/logo", headers=teacher).status_code == 404
