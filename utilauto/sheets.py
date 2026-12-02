"""Add a bill row to the "Alcester Utilities Log" Google Sheet via its Apps Script web app.

The web app (apps_script/Code.gs) does the sheet work: it checks the shared
token, skips bills already logged, and writes the row with the sheet's formulas.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import date
from typing import Any, Dict, Optional

from .config import SheetsConfig
from .keychain import get_password
from .pdftext import BillDetails

log = logging.getLogger(__name__)


class SheetsError(RuntimeError):
    pass


def build_row(key: str, details: BillDetails, file_name: str, run_day: date, cfg: SheetsConfig) -> Dict[str, Any]:
    notes = "Auto-added"
    if details.missing:
        notes += f": check {' and '.join(details.missing)}"
    return {
        "utility": cfg.utility_names.get(key, key),
        "period_start": details.period_start.isoformat() if details.period_start else "",
        "period_end": details.period_end.isoformat() if details.period_end else "",
        "bill_date": details.bill_date.isoformat() if details.bill_date else "",
        "amount": details.amount,
        "adjustment_note": cfg.adjustment_notes.get(key, ""),
        "split": cfg.split,
        "statement": f"{run_day:%b %Y} (draft, not sent)",
        "source": f"{file_name} (auto)",
        "notes": notes,
    }


def log_bill(row: Dict[str, Any], cfg: SheetsConfig, token: Optional[str] = None, timeout: int = 60) -> Dict[str, Any]:
    if not cfg.web_app_url:
        raise SheetsError("sheets.web_app_url is not set in config.toml")
    token = token or get_password(cfg.keychain_service, cfg.keychain_account)
    body = json.dumps({**row, "token": token}).encode()
    req = urllib.request.Request(cfg.web_app_url, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        # Apps Script answers with a redirect; urllib follows it as a GET, which is what Google expects.
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        raise SheetsError(f"Could not reach the sheet web app: {exc}") from exc
    try:
        result = json.loads(text)
    except ValueError:
        raise SheetsError(f"Unexpected reply from the sheet web app (is it deployed with access 'Anyone'?): {text[:200]}")
    if not result.get("ok"):
        raise SheetsError(f"Sheet web app refused the row: {result.get('error', 'unknown error')}")
    return result
