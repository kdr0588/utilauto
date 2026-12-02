"""Read the bill date printed on the PDF, for portals that don't show it next to the download button."""
from __future__ import annotations

import io
import logging
from datetime import date
from typing import Optional

from .dates import labeled_date

log = logging.getLogger(__name__)


def pdf_bill_date(data: bytes, slash_order: str = "MDY", not_after: Optional[date] = None) -> Optional[date]:
    try:
        from pypdf import PdfReader
    except ImportError:
        log.warning("pypdf is not installed; can't read the bill date from the PDF")
        return None
    try:
        reader = PdfReader(io.BytesIO(data))
        text = " ".join((page.extract_text() or "") for page in reader.pages[:2])
    except Exception as exc:
        log.warning("Could not read text from the PDF: %s", exc)
        return None
    return labeled_date(" ".join(text.split()), slash_order, not_after)
