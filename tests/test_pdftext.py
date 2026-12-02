from datetime import date

from pdfutil import make_pdf
from utilauto.pdftext import bill_details, find_amount, find_period


def test_amount_labels_in_order():
    text = "Previous balance $90.00 Payment received -$90.00 Total current charges $105.74 Amount due $105.74"
    assert find_amount(text) == 105.74
    assert find_amount("Total current charges $1,234.50") == 1234.50
    assert find_amount("Current charges $17.50 CR") == -17.50
    assert find_amount("New charges -$7.76") == -7.76
    assert find_amount("nothing here") is None
    assert find_amount("Balance $5.00 Monthly fee $42.88", labels=[r"monthly fee"]) == 42.88


def test_period():
    assert find_period("Billing period: Oct 30, 2026 to Nov 28, 2026") == (date(2026, 10, 30), date(2026, 11, 28))
    assert find_period("Service period 2026-10-07 - 2026-11-06") == (date(2026, 10, 7), date(2026, 11, 6))
    assert find_period("Usage from September 4, 2026 through October 4, 2026") == (date(2026, 9, 4), date(2026, 10, 4))
    assert find_period("Bill date Nov 24, 2026") == (None, None)


def test_bill_details_from_pdf():
    pdf = make_pdf("Bill date: November 24, 2026 Billing period: October 30, 2026 to November 28, 2026 "
                   "Total current charges $105.74")
    d = bill_details(pdf, not_after=date(2026, 12, 1))
    assert (d.bill_date, d.period_start, d.period_end, d.amount) == (
        date(2026, 11, 24), date(2026, 10, 30), date(2026, 11, 28), 105.74)
    assert d.missing == []
    assert bill_details(make_pdf("hello")).missing == ["amount", "period"]
