"""Read the bill date, billing period and amount printed on a bill PDF."""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Sequence

from .dates import find_dates, labeled_date

log = logging.getLogger(__name__)

# Tried in order; the first label followed by a dollar amount wins.
DEFAULT_AMOUNT_LABELS = [
    r"total current charges",
    r"total new charges",
    r"current charges",
    r"new charges",
    r"total charges",
    r"total amount due",
    r"amount due",
]
DEFAULT_PERIOD_LABELS = [
    r"billing period",
    r"service period",
    r"for the period( of)?",
    r"period( covered)?",
    r"billed from",
]
_MONEY = re.compile(r"(-)?\s*\$\s*(-)?\s*([\d,]+\.\d{2})\s*(CR\b)?", re.I)


@dataclass
class BillDetails:
    bill_date: Optional[date] = None
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    amount: Optional[float] = None
    text: str = ""

    @property
    def missing(self) -> List[str]:
        out = []
        if self.amount is None:
            out.append("amount")
        if not (self.period_start and self.period_end):
            out.append("period")
        return out


def pdf_text(data: bytes, pages: int = 3) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        log.warning("pypdf is not installed; can't read the bill PDF")
        return ""
    try:
        reader = PdfReader(io.BytesIO(data))
        text = " ".join((p.extract_text() or "") for p in reader.pages[:pages])
    except Exception as exc:
        log.warning("Could not read text from the PDF: %s", exc)
        return ""
    return " ".join(text.split())


def find_amount(text: str, labels: Sequence[str] = ()) -> Optional[float]:
    for label in list(labels) + DEFAULT_AMOUNT_LABELS:
        for m in re.finditer(label, text, re.I):
            mm = _MONEY.search(text[m.end(): m.end() + 80])
            if mm:
                value = float(mm.group(3).replace(",", ""))
                if mm.group(1) or mm.group(2) or mm.group(4):
                    value = -value
                return value
    return None


def find_period(text: str, slash_order: str = "MDY", labels: Sequence[str] = ()):
    for label in list(labels) + DEFAULT_PERIOD_LABELS:
        for m in re.finditer(label, text, re.I):
            dates = find_dates(text[m.end(): m.end() + 100], slash_order)
            if len(dates) >= 2 and dates[0] < dates[1] and (dates[1] - dates[0]).days <= 200:
                return dates[0], dates[1]
    # Fallback: "Oct 30, 2026 to Nov 28, 2026" anywhere.
    dates_with_text = re.finditer(r"(?P<a>.{6,25}?)\s+(to|-|–|—|through)\s+(?P<b>.{6,25})", text)
    for m in dates_with_text:
        a, b = find_dates(m.group("a"), slash_order), find_dates(m.group("b"), slash_order)
        if a and b and a[-1] < b[0] and (b[0] - a[-1]).days <= 200:
            return a[-1], b[0]
    return None, None


def bill_details(
    data: bytes,
    slash_order: str = "MDY",
    not_after: Optional[date] = None,
    amount_labels: Sequence[str] = (),
    period_labels: Sequence[str] = (),
) -> BillDetails:
    text = pdf_text(data)
    if not text:
        return BillDetails()
    start, end = find_period(text, slash_order, period_labels)
    return BillDetails(
        bill_date=labeled_date(text, slash_order, not_after),
        period_start=start,
        period_end=end,
        amount=find_amount(text, amount_labels),
        text=text,
    )
