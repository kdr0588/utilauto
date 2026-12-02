"""Find bill dates in the text of a bill-history row."""
from __future__ import annotations

import re
from datetime import date
from typing import List, Optional, Sequence, Tuple

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sept|sep|oct|nov|dec)[a-z]*\.?"

_PATTERNS = [
    # 2026-11-24 or 2026/11/24
    ("ymd", re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    # November 24, 2026 / Nov. 24 2026
    ("mdy_name", re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)),
    # 24 November 2026 / 24-Nov-2026
    ("dmy_name", re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s-]+{_MON}[\s,-]+(\d{{4}})\b", re.I)),
    # 11/24/2026 or 24/11/2026 (order from config)
    ("slash", re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")),
]


def _month(name: str) -> int:
    name = name.lower().rstrip(".")
    return _MONTHS["sept" if name.startswith("sept") else name[:3]]


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str, slash_order: str = "MDY") -> List[date]:
    """All dates in text, in the order they appear."""
    found: List[Tuple[int, date]] = []
    taken: List[Tuple[int, int]] = []
    for kind, pat in _PATTERNS:
        for m in pat.finditer(text or ""):
            span = m.span()
            if any(s < span[1] and span[0] < e for s, e in taken):
                continue
            g = m.groups()
            if kind == "ymd":
                dt = _safe_date(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "mdy_name":
                dt = _safe_date(int(g[2]), _month(g[0]), int(g[1]))
            elif kind == "dmy_name":
                dt = _safe_date(int(g[2]), _month(g[1]), int(g[0]))
            else:
                a, b, y = int(g[0]), int(g[1]), int(g[2])
                dt = _safe_date(y, a, b) if slash_order == "MDY" else _safe_date(y, b, a)
            if dt:
                found.append((span[0], dt))
                taken.append(span)
    found.sort(key=lambda t: t[0])
    return [d for _, d in found]


def first_date(text: str, slash_order: str = "MDY", not_after: Optional[date] = None) -> Optional[date]:
    """The first date in the row, which on bill-history tables is the bill or statement date.

    Dates after `not_after` (e.g. a future due date) are ignored.
    """
    for d in find_dates(text, slash_order):
        if not_after is None or d <= not_after:
            return d
    return None


def pick_latest(rows: Sequence[Tuple[int, str]], slash_order: str = "MDY", today: Optional[date] = None) -> Tuple[int, Optional[date]]:
    """Given (index, row_text) pairs in page order, return the index with the newest bill date.

    If no row has a readable date, return the first row (portals list newest first).
    """
    if not rows:
        raise ValueError("no rows")
    best_idx, best_date = rows[0][0], None
    for idx, text in rows:
        d = first_date(text, slash_order, not_after=today)
        if d and (best_date is None or d > best_date):
            best_idx, best_date = idx, d
    return best_idx, best_date


_LABEL = re.compile(
    r"(bill(ing)?|statement|invoice|issue|document)\s+date|date\s+of\s+(bill|statement|invoice)|bill\s+issued",
    re.I,
)


def labeled_date(text: str, slash_order: str = "MDY", not_after: Optional[date] = None) -> Optional[date]:
    """The date right after a label such as 'Bill date:' or 'Statement date'."""
    for m in _LABEL.finditer(text or ""):
        d = first_date(text[m.end(): m.end() + 60], slash_order, not_after)
        if d:
            return d
    return None
