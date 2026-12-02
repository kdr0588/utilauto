from datetime import date

from utilauto.dates import find_dates, first_date, labeled_date, pick_latest


def test_formats():
    assert find_dates("Bill date November 24, 2026") == [date(2026, 11, 24)]
    assert find_dates("Nov. 24 2026") == [date(2026, 11, 24)]
    assert find_dates("Sept 3, 2026") == [date(2026, 9, 3)]
    assert find_dates("24 Nov 2026") == [date(2026, 11, 24)]
    assert find_dates("2026-11-24") == [date(2026, 11, 24)]
    assert find_dates("11/24/2026") == [date(2026, 11, 24)]
    assert find_dates("24/11/2026", "DMY") == [date(2026, 11, 24)]
    assert find_dates("no date here") == []


def test_order_and_future_due_date_skipped():
    row = "Nov 24, 2026  $120.55  Due Dec 15, 2026  Download"
    assert find_dates(row) == [date(2026, 11, 24), date(2026, 12, 15)]
    assert first_date(row, not_after=date(2026, 12, 1)) == date(2026, 11, 24)


def test_pick_latest():
    rows = [(0, "Oct 24, 2026 PDF"), (1, "Nov 24, 2026 PDF"), (2, "Sep 24, 2026 PDF")]
    assert pick_latest(rows, today=date(2026, 12, 1)) == (1, date(2026, 11, 24))


def test_pick_latest_without_dates_takes_first():
    assert pick_latest([(0, "Download"), (1, "Download")]) == (0, None)


def test_labeled_date():
    text = "Account 123 Printed 2026-12-01 Bill date: November 24, 2026 Due date Dec 15, 2026"
    assert labeled_date(text) == date(2026, 11, 24)
    assert labeled_date("Statement Date Nov 24 2026") == date(2026, 11, 24)
    assert labeled_date("Amount $120 on Nov 24, 2026") is None
