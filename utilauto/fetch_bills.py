"""Download the newest Toronto Hydro and Distributel bills into Google Drive.

Usage (from the repo folder):
    .venv/bin/python -m utilauto.fetch_bills                  # normal run (what the schedule does)
    .venv/bin/python -m utilauto.fetch_bills --headed --dry-run   # watch it, save nothing
    .venv/bin/python -m utilauto.fetch_bills --only hydro --force
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import List, Optional

from .config import Config, load_config
from .keychain import KeychainError, get_password
from .notify import notify
from .pdftext import bill_details
from .sheets import build_row, log_bill
from .providers import ALIASES, PROVIDERS
from .storage import (
    DriveNotFoundError,
    bill_already_saved,
    bill_filename,
    find_my_drive,
    has_bill_this_month,
    is_pdf,
    month_folder,
    same_content_saved,
    write_atomic,
)

log = logging.getLogger("utilauto")

SAVED, NOTHING_NEW, SKIPPED, FAILED, FOUND = "saved", "nothing new", "skipped", "failed", "found"
SHEET_FAILED = "saved, sheet not updated"


def setup_logging(log_dir: Path, verbose: bool) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    file_handler = RotatingFileHandler(log_dir / "fetch_bills.log", maxBytes=1_000_000, backupCount=5)
    file_handler.setFormatter(fmt)
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    root = logging.getLogger()
    root.handlers[:] = [file_handler, stream]
    root.setLevel(logging.DEBUG if verbose else logging.INFO)


def save_debug(page, log_dir: Path, key: str) -> Optional[Path]:
    """Screenshot + HTML of the page at the moment something went wrong."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    shot = log_dir / f"{stamp}-{key}.png"
    try:
        page.screenshot(path=str(shot), full_page=True)
        (log_dir / f"{stamp}-{key}.html").write_text(page.content(), encoding="utf-8")
        log.info("Saved debug screenshot: %s", shot)
        return shot
    except Exception as exc:
        log.warning("Could not save debug screenshot: %s", exc)
        return None


def run_provider(pw, key: str, cfg: Config, base: Optional[Path], today: date, args, headed: bool = False) -> tuple:
    pcfg = cfg.providers[key]
    provider = PROVIDERS[key](pcfg, cfg)
    name = provider.display_name

    if not pcfg.username:
        return name, FAILED, f"no username set in config.toml [{key}]"
    if base and not args.force and not args.dry_run and has_bill_this_month(base, pcfg.file_label, today):
        return name, SKIPPED, f"already saved in {today:%Y-%m} folder"

    password = get_password(pcfg.keychain_service, pcfg.username)

    profile = cfg.browser_profile_dir / key
    profile.mkdir(parents=True, exist_ok=True)
    context = pw.chromium.launch_persistent_context(
        str(profile),
        # Optional: point at a different Chromium/Chrome binary.
        executable_path=os.environ.get("UTILAUTO_BROWSER_PATH") or None,
        headless=not headed,
        accept_downloads=True,
        locale="en-CA",
        timezone_id="America/Toronto",
        viewport={"width": 1366, "height": 900},
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(30000)
    try:
        bill = provider.find_latest_bill(page, password)
        if args.inspect:
            log.info("Pausing in the Playwright Inspector. Close it or press Resume to continue.")
            page.pause()

        when = bill.bill_date.isoformat() if bill.bill_date else "unknown date"
        if base and bill.bill_date:
            existing = bill_already_saved(base, pcfg.file_label, bill.bill_date)
            if existing and not args.force:
                return name, NOTHING_NEW, f"newest bill ({when}) is already saved: {existing.parent.name}/{existing.name}"

        data = provider.download(page, bill)
        if not is_pdf(data):
            raise RuntimeError("Downloaded file is not a PDF")
        details = bill_details(data, cfg.slash_date_order, today, pcfg.amount_labels, pcfg.period_labels)
        log.info("%s: PDF says bill date %s, period %s to %s, amount %s", name,
                 details.bill_date, details.period_start, details.period_end,
                 "?" if details.amount is None else f"${details.amount:,.2f}")
        if details.missing:
            log.info("%s: could not read %s. PDF text starts: %s", name,
                     " and ".join(details.missing), details.text[:1500])
        if bill.bill_date is None:
            bill.bill_date = details.bill_date
            when = bill.bill_date.isoformat() if bill.bill_date else "unknown date"
            log.info("%s: bill date from the PDF: %s", name, when)
            if base and bill.bill_date and not args.force:
                existing = bill_already_saved(base, pcfg.file_label, bill.bill_date)
                if existing:
                    return name, NOTHING_NEW, f"newest bill ({when}) is already saved: {existing.parent.name}/{existing.name}"
        file_name = bill_filename(bill.bill_date, pcfg.file_label, today)
        row = build_row(key, details, file_name, today, cfg.sheets)
        if args.dry_run:
            if cfg.sheets.enabled:
                log.info("%s: would add sheet row: %s", name, row)
            return name, FOUND, f"found bill dated {when}, {len(data) // 1024} KB (dry run, not saved)"

        assert base is not None
        dup = same_content_saved(base, pcfg.file_label, data)
        if dup and not args.force:
            return name, NOTHING_NEW, f"newest bill is the same file as {dup.parent.name}/{dup.name}"

        target = month_folder(base, today) / file_name
        write_atomic(target, data)
        detail = f"{target.parent.name}/{target.name}"
        if not cfg.sheets.enabled:
            return name, SAVED, detail
        try:
            result = log_bill(row, cfg.sheets)
        except Exception as exc:  # the PDF is saved either way
            log.error("%s: sheet not updated: %s", name, exc)
            return name, SHEET_FAILED, f"{detail}; sheet NOT updated ({exc})"
        log.info("%s: sheet row %s (%s)", name, result.get("row"), result.get("status"))
        note = " (check amount/period)" if details.missing else ""
        return name, SAVED, f"{detail}; sheet row {result.get('row')} {result.get('status')}{note}"
    except Exception:
        save_debug(page, cfg.log_dir, key)
        raise
    finally:
        context.close()


def _failure(name: str, exc: BaseException) -> tuple:
    return name, FAILED, (str(exc).splitlines() or [type(exc).__name__])[0][:200]


def run_with_fallback(pw, key: str, name: str, cfg: Config, base: Optional[Path], today: date, args) -> tuple:
    """Run headless; if the login or download fails, retry once in a visible browser window.

    Some sites block or behave differently for headless browsers. Keychain and
    config problems are not retried, since a window can't fix them.
    """
    try:
        return run_provider(pw, key, cfg, base, today, args, headed=args.headed)
    except KeychainError as exc:
        log.error("%s failed: %s", name, exc)
        return _failure(name, exc)
    except Exception as exc:
        log.exception("%s failed%s", name, "" if args.headed else " (headless)")
        if args.headed or args.no_headed_retry or not cfg.headed_retry:
            return _failure(name, exc)
    log.warning("%s: retrying in a visible browser window", name)
    try:
        name_, status, detail = run_provider(pw, key, cfg, base, today, args, headed=True)
        return name_, status, f"{detail} (needed a visible browser window)"
    except Exception as exc:
        log.exception("%s failed again in a visible browser window", name)
        return _failure(name, exc)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", action="append", help="hydro, distributel, gas or water (repeatable)")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--no-headed-retry", action="store_true",
                    help="don't retry a failed site in a visible browser window")
    ap.add_argument("--dry-run", action="store_true", help="log in and find the bill, but save nothing")
    ap.add_argument("--force", action="store_true", help="download even if this month's bill is already saved")
    ap.add_argument("--inspect", action="store_true", help="pause in the Playwright Inspector on the bills page (use with --headed)")
    ap.add_argument("--no-notify", action="store_true", help="skip the macOS notification")
    ap.add_argument("--config", type=Path, help="path to config.toml")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    setup_logging(cfg.log_dir, args.verbose)
    today = date.today()
    log.info("=== utilauto run %s%s ===", today.isoformat(), " (dry run)" if args.dry_run else "")

    keys = list(cfg.providers)
    if args.only:
        try:
            keys = [ALIASES[o.lower()] for o in args.only]
        except KeyError as exc:
            ap.error(f"unknown provider {exc}; use hydro, distributel, gas or water")
    keys = [k for k in keys if k in cfg.providers and cfg.providers[k].enabled]

    base: Optional[Path] = None
    try:
        base = find_my_drive(cfg.my_drive_path) / cfg.folder
        log.info("Saving to %s", base)
    except DriveNotFoundError as exc:
        if not args.dry_run:
            log.error("%s", exc)
            if not args.no_notify:
                notify("Utility bills: failed", "Google Drive folder not found. See log.")
            return 2
        log.warning("%s (ignored for dry run)", exc)

    from playwright.sync_api import sync_playwright  # imported late so --help works without it

    results = []
    with sync_playwright() as pw:
        for key in keys:
            name = PROVIDERS[key].display_name
            results.append(run_with_fallback(pw, key, name, cfg, base, today, args))

    for name, status, detail in results:
        log.info("%s: %s, %s", name, status, detail)

    failed = [r for r in results if r[1] in (FAILED, SHEET_FAILED)]
    if not args.no_notify:
        is_catch_up = today.day != 1
        quiet = is_catch_up and not failed and all(r[1] in (SKIPPED, NOTHING_NEW) for r in results)
        if not quiet:
            lines = [f"{n}: {s}" for n, s, _ in results]
            title = "Utility bills: problem, see log" if failed else "Utility bills"
            notify(title, "; ".join(lines) or "nothing to do")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
