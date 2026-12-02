from datetime import date

import pytest

from utilauto import storage

PDF = b"%PDF-1.4\nfake bill\n%%EOF"


def test_find_my_drive_autodetect(tmp_path):
    drive = tmp_path / "Library/CloudStorage/GoogleDrive-someone/My Drive"
    drive.mkdir(parents=True)
    assert storage.find_my_drive("", home=tmp_path) == drive


def test_find_my_drive_ambiguous(tmp_path):
    for acct in ("a", "b"):
        (tmp_path / f"Library/CloudStorage/GoogleDrive-{acct}/My Drive").mkdir(parents=True)
    with pytest.raises(storage.DriveNotFoundError, match="More than one"):
        storage.find_my_drive("", home=tmp_path)


def test_find_my_drive_configured_missing(tmp_path):
    with pytest.raises(storage.DriveNotFoundError):
        storage.find_my_drive(str(tmp_path / "nope"))


def test_naming_and_dedupe(tmp_path):
    run = date(2026, 12, 1)
    bill = date(2026, 11, 24)
    name = storage.bill_filename(bill, "Toronto Hydro", run)
    assert name == "2026-11-24 Toronto Hydro.pdf"
    assert storage.bill_filename(None, "Distributel", run) == "2026-12-01 Distributel (bill date unknown).pdf"

    assert not storage.has_bill_this_month(tmp_path, "Toronto Hydro", run)
    target = storage.month_folder(tmp_path, run) / name
    storage.write_atomic(target, PDF)
    assert target.read_bytes() == PDF
    assert not list(target.parent.glob("*.part"))

    assert storage.has_bill_this_month(tmp_path, "Toronto Hydro", run)
    assert not storage.has_bill_this_month(tmp_path, "Distributel", run)
    assert storage.bill_already_saved(tmp_path, "Toronto Hydro", bill) == target
    assert storage.bill_already_saved(tmp_path, "Toronto Hydro", date(2026, 12, 24)) is None
    assert storage.same_content_saved(tmp_path, "Toronto Hydro", PDF) == target
    assert storage.same_content_saved(tmp_path, "Toronto Hydro", PDF + b"x") is None


def test_is_pdf():
    assert storage.is_pdf(PDF)
    assert not storage.is_pdf(b"<html>login</html>")
