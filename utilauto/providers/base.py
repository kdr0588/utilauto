"""Generic "log in to a billing portal and grab the newest bill PDF" logic.

Neither portal publishes its page layout, so this code finds things the way a
person would: the password box, a link that says "Bills" or "Billing history",
and a "Download" / "PDF" button in the row with the newest date. Every guess
can be overridden in config.toml under [<provider>.selectors] if a site needs it.
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional

from ..config import Config, ProviderConfig
from ..dates import first_date, labeled_date, pick_latest
from ..storage import is_pdf

log = logging.getLogger(__name__)


DOWNLOAD_WORDS = r"download|\bpdf\b"


class LoginError(RuntimeError):
    pass


class BillNotFoundError(RuntimeError):
    pass


@dataclass
class LatestBill:
    bill_date: Optional[date]
    frame: object  # playwright Frame that holds the download control
    candidate_id: str
    label: str
    row_text: str


# Finds visible clickable elements whose text, aria-label, title or href matches
# a pattern, tags each with data-utilauto=<n>, and returns the text of the row it
# sits in (table row, list item, or nearest ancestor that contains a date).
_FIND_CANDIDATES_JS = r"""
([pattern, prefix]) => {
  const re = new RegExp(pattern, 'i');
  const dateRe = /(\d{4}[-\/.]\d{1,2}[-\/.]\d{1,2}|\d{1,2}\/\d{1,2}\/\d{4}|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|\d{1,2}[\s-]+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s,-]+\d{4})/i;
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && st.visibility !== 'hidden' && st.display !== 'none';
  };
  const out = [];
  const CLICKABLE = 'a, button, [role=button], [role=link], [onclick], [ng-click], [data-ng-click], input[type=button]';
  const ICONS = 'i, svg, img, span[class*=icon i], span[class*=glyph i], span[class*=fa-]';
  const els = document.querySelectorAll(CLICKABLE + ', ' + ICONS);
  const cls = (e) => (e.getAttribute && e.getAttribute('class')) || '';
  for (const el of els) {
    // A bare icon counts only if it isn't inside a link/button (that one is checked itself).
    if (!el.matches(CLICKABLE) && el.parentElement && el.parentElement.closest(CLICKABLE)) continue;
    if (!visible(el)) continue;
    let label = [el.innerText, el.value, el.getAttribute('aria-label'), el.getAttribute('title'),
                 el.getAttribute('href'), el.getAttribute('alt'), el.hasAttribute('download') ? 'download' : '',
                 cls(el)]
                .filter(Boolean).join(' | ');
    el.querySelectorAll('[aria-label],[title],img[alt],[class],use').forEach((c) => {
      label += ' | ' + (c.getAttribute('aria-label') || c.getAttribute('title') || c.getAttribute('alt') || '')
             + ' ' + cls(c) + ' ' + (c.getAttribute('href') || c.getAttribute('xlink:href') || '');
    });
    // Table column header, e.g. an unlabeled icon under a "Download" heading.
    const td = el.closest('td, [role=gridcell], [role=cell]');
    if (td && td.cellIndex !== undefined) {
      const table = td.closest('table');
      const head = table && (table.querySelector('thead tr') || table.rows[0]);
      const th = head && head.cells[td.cellIndex];
      if (th && th !== td) label += ' | column: ' + (th.innerText || '').trim();
    }
    if (!re.test(label)) continue;
    let row = el.closest('tr, li, [role=row]');
    if (!row || !dateRe.test(row.innerText || '')) {
      row = null;
      let n = el.parentElement;
      for (let i = 0; i < 6 && n; i++, n = n.parentElement) {
        if (dateRe.test(n.innerText || '')) { row = n; break; }
      }
    }
    const id = prefix + out.length;
    el.setAttribute('data-utilauto', id);
    out.push({ id, label: label.replace(/\s+/g, ' ').slice(0, 200),
               rowText: (row ? row.innerText : '').replace(/\s+/g, ' ').slice(0, 400) });
  }
  return out;
}
"""


class PortalProvider:
    display_name = "Portal"
    default_selectors: Dict[str, str] = {
        # CSS selectors
        "username": (
            "input[type=email], input[autocomplete=username], input[name*=user i], input[id*=user i], "
            "input[name*=email i], input[id*=email i], input[name*=login i], input[id*=login i]"
        ),
        "password": "input[type=password]",
        "submit": "button[type=submit], input[type=submit]",
        # Regular expressions matched against link / button text
        "next_button": r"^\s*(next|continue)\s*$",
        "bills_link": r"bill(ing)? history|view (my |your )?bills?|past bills|my bills|statements?|invoices?|billing",
        "download": r"download|\bpdf\b|view (your )?bill|view statement|view invoice",
        "login_error": r"incorrect|invalid|not recogni[sz]ed|try again|locked",
        "interstitial_skip": r"^\s*(skip( mfa| for now)?|remind me later|not now|maybe later|no,? thanks)\s*$",
    }

    default_bills_url = ""

    def __init__(self, pcfg: ProviderConfig, cfg: Config):
        self.pcfg = pcfg
        self.cfg = cfg
        self.sel = {**self.default_selectors, **pcfg.selectors}

    # ---------- helpers ----------
    def _first_visible(self, page, css: str, timeout_ms: int = 0):
        """First visible element matching css in any frame, or None."""
        deadline = time.monotonic() + timeout_ms / 1000
        while True:
            for frame in page.frames:
                loc = frame.locator(css)
                try:
                    for i in range(min(loc.count(), 10)):
                        el = loc.nth(i)
                        if el.is_visible():
                            return el
                except Exception:
                    continue
            if time.monotonic() >= deadline:
                return None
            page.wait_for_timeout(500)

    def _settle(self, page, timeout_ms: int = 15000) -> None:
        try:
            page.wait_for_load_state("networkidle", timeout=timeout_ms)
        except Exception:
            pass  # many portals poll forever; that's fine

    def _click_by_text(self, page, pattern: str, roles=("link", "button", "menuitem", "tab")) -> bool:
        rx = re.compile(pattern, re.I)
        for frame in page.frames:
            for role in roles:
                loc = frame.get_by_role(role, name=rx)
                try:
                    for i in range(min(loc.count(), 10)):
                        el = loc.nth(i)
                        if el.is_visible():
                            log.info("%s: clicking %s %r", self.display_name, role, (el.inner_text() or "").strip()[:60])
                            el.click()
                            return True
                except Exception:
                    continue
        return False

    # ---------- steps ----------
    def login(self, page, password: str) -> None:
        log.info("%s: opening %s", self.display_name, self.pcfg.login_url)
        page.goto(self.pcfg.login_url, wait_until="domcontentloaded", timeout=60000)
        self._settle(page)

        user_field = self._first_visible(page, self.sel["username"], timeout_ms=15000)
        pw_field = self._first_visible(page, self.sel["password"])
        if not user_field and not pw_field:
            # The login page may be a landing page with a "Log in" button.
            if self._click_by_text(page, r"^\s*(log ?in|sign ?in|my ?account)\s*$"):
                self._settle(page)
                user_field = self._first_visible(page, self.sel["username"], timeout_ms=15000)
                pw_field = self._first_visible(page, self.sel["password"])
        if not user_field and not pw_field:
            log.info("%s: no login form shown; assuming the saved browser session is still signed in", self.display_name)
            return

        if user_field:
            user_field.fill(self.pcfg.username)
        if not pw_field:
            # Two-step login: username first, then password on the next screen.
            submit = self._first_visible(page, self.sel["submit"])
            if submit:
                submit.click()
            elif not self._click_by_text(page, self.sel["next_button"], roles=("button",)):
                user_field.press("Enter")
            pw_field = self._first_visible(page, self.sel["password"], timeout_ms=20000)
            if not pw_field:
                raise LoginError("Entered the username but no password box appeared.")

        pw_field.fill(password)
        pw_field.press("Enter")
        log.info("%s: submitted login form", self.display_name)

        # Wait for the password box to go away.
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            page.wait_for_timeout(1000)
            if not self._first_visible(page, self.sel["password"]):
                break
        else:
            body = ""
            try:
                body = page.inner_text("body")[:3000]
            except Exception:
                pass
            if re.search(self.sel["login_error"], body, re.I):
                raise LoginError("The site rejected the login. Check the username in config.toml and the Keychain password.")
            raise LoginError("Still on the login page 45 seconds after submitting (possible CAPTCHA or new verification step).")
        self._settle(page)
        self._skip_interstitials(page)
        log.info("%s: logged in, now at %s", self.display_name, page.url)

    def _skip_interstitials(self, page) -> None:
        """Dismiss post-login prompts such as Enbridge's "Enable MFA? Skip MFA"."""
        for _ in range(3):
            if not self._click_by_text(page, self.sel["interstitial_skip"], roles=("button", "link")):
                return
            log.info("%s: skipped a post-login prompt", self.display_name)
            self._settle(page)
            page.wait_for_timeout(1000)

    def select_account(self, page) -> None:
        """If the portal shows several accounts, pick the one at the configured address."""
        addr = self.pcfg.address_match.strip()
        if not addr:
            return
        rx = re.compile(re.escape(addr), re.I)

        for frame in page.frames:
            for sel in frame.locator("select").all():
                try:
                    options = sel.locator("option").all_inner_texts()
                except Exception:
                    continue
                match = next((o for o in options if rx.search(o)), None)
                if match:
                    log.info("%s: choosing account %r from dropdown", self.display_name, match.strip())
                    sel.select_option(label=match)
                    self._settle(page)
                    return

        for frame in page.frames:
            loc = frame.get_by_text(rx)
            try:
                if loc.count() and loc.first.is_visible():
                    clickable = loc.first.locator(
                        "xpath=ancestor-or-self::*[self::a or self::button or @role='button' or @role='link' or @role='radio' or self::label][1]"
                    )
                    if clickable.count():
                        log.info("%s: choosing account at %r", self.display_name, addr)
                        clickable.first.click()
                        self._settle(page)
                    else:
                        log.info("%s: account at %r is shown on the page", self.display_name, addr)
                    return
            except Exception:
                continue
        log.warning("%s: address %r not found on the page; continuing with the default account", self.display_name, addr)

    def go_to_bills(self, page) -> None:
        bills_url = self.pcfg.bills_url or self.default_bills_url
        if bills_url:
            log.info("%s: opening bills page %s", self.display_name, bills_url)
            page.goto(bills_url, wait_until="domcontentloaded", timeout=60000)
        elif not self._click_by_text(page, self.sel["bills_link"]):
            log.warning("%s: no bills/billing link found; looking for a bill on the current page", self.display_name)
        self._settle(page)

    def _candidates(self, page, pattern: str, prefix: str) -> List[tuple]:
        found = []
        for f_idx, frame in enumerate(page.frames):
            try:
                items = frame.evaluate(_FIND_CANDIDATES_JS, [pattern, f"{prefix}{f_idx}-"])
            except Exception:
                continue
            for item in items:
                found.append((frame, item))
        return found

    def _scan(self, page) -> List[tuple]:
        cands: List[tuple] = []
        for _ in range(3):  # bill lists often load a moment after the page
            cands = self._candidates(page, self.sel["download"], "c")
            if cands:
                break
            page.wait_for_timeout(3000)
        for i, (_, c) in enumerate(cands):
            log.info("%s: candidate %d: %r | row: %r", self.display_name, i, c["label"][:80], c["rowText"][:120])
        return cands

    def _page_bill_date(self, page) -> Optional[date]:
        """A date labelled 'Bill date', 'Statement date', etc. anywhere on the page."""
        for frame in page.frames:
            try:
                text = frame.inner_text("body")
            except Exception:
                continue
            d = labeled_date(text, self.cfg.slash_date_order, not_after=date.today())
            if d:
                return d
        return None

    def find_latest_bill(self, page, password: str) -> LatestBill:
        self.login(page, password)
        self.select_account(page)
        self.go_to_bills(page)

        cands = self._scan(page)
        if not cands:
            raise BillNotFoundError("No download / PDF / view-bill button found on the bills page.")

        # If nothing has a date and nothing is an actual download, the matches are
        # menu links like "View bills & other documents": follow one and look again.
        has_dates = any(first_date(c["rowText"], self.cfg.slash_date_order) for _, c in cands)
        is_download = [bool(re.search(DOWNLOAD_WORDS, c["label"], re.I)) for _, c in cands]
        if not has_dates and not any(is_download):
            frame, c = cands[0]
            log.info("%s: following %r to the bill list", self.display_name, c["label"][:60])
            frame.locator(f'[data-utilauto="{c["id"]}"]').first.click()
            self._settle(page)
            page.wait_for_timeout(2000)
            cands = self._scan(page)
            if not cands:
                raise BillNotFoundError("Opened the bill list but found no download / PDF button.")
            is_download = [bool(re.search(DOWNLOAD_WORDS, c["label"], re.I)) for _, c in cands]

        rows = [(i, c["rowText"]) for i, (_, c) in enumerate(cands)]
        idx, bill_date = pick_latest(rows, self.cfg.slash_date_order, today=date.today())
        if bill_date is None and any(is_download) and not is_download[idx]:
            idx = is_download.index(True)  # prefer a real Download / PDF button
        frame, c = cands[idx]
        if bill_date is None:
            bill_date = self._page_bill_date(page)
            if bill_date:
                log.info("%s: bill date %s read from the page", self.display_name, bill_date)
            else:
                log.info("%s: no bill date on the page; will read it from the PDF", self.display_name)
        log.info("%s: newest bill %s (%r)", self.display_name, bill_date, c["label"][:80])
        return LatestBill(bill_date, frame, c["id"], c["label"], c["rowText"])

    def download(self, page, bill: LatestBill, timeout_s: int = 60) -> bytes:
        """Click the bill's control and capture the PDF, whether the site downloads it,
        opens it in a new tab, or shows a viewer with its own Download button."""
        context = page.context
        downloads, pdf_responses, new_pages = [], [], []

        def on_download(d):
            downloads.append(d)

        def on_response(r):
            try:
                ct = (r.headers or {}).get("content-type", "").lower()
            except Exception:
                ct = ""
            try:
                cd = (r.headers or {}).get("content-disposition", "").lower()
            except Exception:
                cd = ""
            if ("application/pdf" in ct or ".pdf" in cd or "attachment" in cd
                    or r.url.lower().split("?")[0].endswith(".pdf")):
                pdf_responses.append(r)

        def on_page(p):
            new_pages.append(p)
            p.on("download", on_download)

        page.on("download", on_download)
        context.on("response", on_response)
        context.on("page", on_page)

        bill.frame.locator(f'[data-utilauto="{bill.candidate_id}"]').first.click()
        tried_second_step = False
        deadline = time.monotonic() + timeout_s
        try:
            while time.monotonic() < deadline:
                page.wait_for_timeout(500)
                data = self._collect_pdf(context, downloads, pdf_responses)
                if data:
                    return data
                # After 10 s with nothing, the click may have opened a viewer or
                # dialog that has its own Download button.
                if not tried_second_step and deadline - time.monotonic() < timeout_s - 10:
                    tried_second_step = True
                    target = new_pages[-1] if new_pages else page
                    self._settle(target, 5000)
                    second = self._candidates(target, r"download|\bpdf\b|save", "s")
                    if target is page:
                        # Prefer a different button (e.g. in a viewer), but some sites
                        # (Toronto Hydro) only send the PDF on a second click of the same one.
                        others = [(f, c) for f, c in second if c["label"] != bill.label]
                        same = [(f, c) for f, c in second if c["label"] == bill.label]
                        second = others or same
                    if second:
                        frame, c = second[0]
                        log.info("%s: clicking %r in the bill viewer", self.display_name, c["label"][:60])
                        frame.locator(f'[data-utilauto="{c["id"]}"]').first.click()
            raise BillNotFoundError(f"Clicked the bill but no PDF arrived within {timeout_s} seconds.")
        finally:
            try:
                context.remove_listener("response", on_response)
                context.remove_listener("page", on_page)
                page.remove_listener("download", on_download)
            except Exception:
                pass

    def _collect_pdf(self, context, downloads, pdf_responses) -> Optional[bytes]:
        for d in list(downloads):
            try:
                path = d.path()
                if path:
                    data = Path(path).read_bytes()
                    if is_pdf(data):
                        return data
            except Exception as exc:
                log.debug("download read failed: %s", exc)
        for r in list(pdf_responses):
            try:
                data = r.body()
                if is_pdf(data):
                    return data
            except Exception:
                pass
            try:
                if r.request.method == "GET":
                    resp = context.request.get(r.url)
                    data = resp.body()
                    if is_pdf(data):
                        return data
            except Exception as exc:
                log.debug("refetch of %s failed: %s", r.url, exc)
        return None
