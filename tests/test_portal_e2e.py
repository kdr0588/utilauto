"""End-to-end test against a fake billing portal served locally.

It checks the generic portal logic (login, choosing the 23 Alcester account,
finding the newest bill, capturing the PDF, saving to the Drive folder). It
cannot prove the real Toronto Hydro / Distributel pages work; that needs a
first run on the Mac.

Skipped when Playwright or a Chromium browser is not available.
Set UTILAUTO_BROWSER_PATH to use a specific Chromium binary.
"""
from __future__ import annotations

import http.server
import json
import os
import threading
import urllib.parse
from datetime import date
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

from pdfutil import make_pdf  # noqa: E402

LOGIN = """<html><body><h1>Sign in</h1>
<form method=post action=/do-login>
<label>Email <input type=email name=email id=email></label>
<label>Password <input type=password name=pw></label>
<button type=submit>Log in</button></form></body></html>"""

DASH = """<html><body><h1>My accounts</h1>
<a href=/account?id=1>12 Other Street</a><br>
<a href=/account?id=2>23 Alcester Court</a></body></html>"""

ACCOUNT = """<html><body><h1>Account {id}</h1><nav><a href=/bills?id={id}>Billing history</a></nav></body></html>"""

# Rows deliberately out of order; each row also has a later due date.
BILLS = """<html><body><h1>Billing history</h1><table>
<tr><th>Bill date</th><th>Amount</th><th>Due</th><th></th></tr>
<tr><td>Oct 24, 2026</td><td>$101</td><td>Nov 14, 2026</td><td>{l1}</td></tr>
<tr><td>Nov 24, 2026</td><td>$120</td><td>Dec 15, 2026</td><td>{l2}</td></tr>
<tr><td>Sep 24, 2026</td><td>$99</td><td>Oct 15, 2026</td><td>{l3}</td></tr>
</table></body></html>"""


# Toronto Hydro style: one Download link on the account summary, bill date
# shown elsewhere on the page (not in the link's row).
SUMMARY = """<html><body><h1>Account summary</h1>
<section><h2>Your latest bill</h2><p>Bill date: November 24, 2026</p><p>Amount due $120.00</p></section>
<section><div><div><div><div><div><div><div><a href="/pdf/2" download>Download</a>
</div></div></div></div></div></div></div></section></body></html>"""

# Distributel style: a menu page whose matches are only navigation links.
MENU = """<html><body><h1>Billing &amp; Payment</h1>
<a href="/invoices">View bills &amp; other documents</a>
<div>Last invoiced amount $.00 <a href="/invoices">View bill</a></div></body></html>"""

# Distributel bill list: Date | Type | Download, where Download is an unlabeled icon.
ICONCOL = """<html><head><style>.ico{display:inline-block;width:16px;height:16px;cursor:pointer}</style></head>
<body><h1>View bills</h1><table>
<thead><tr><th>Date</th><th>Type</th><th>Download</th></tr></thead>
<tr><td>November 6, 2026</td><td>Invoice</td><td><span class="ico glyphicon glyphicon-save" ng-click="get(2)" data-n="2"></span></td></tr>
<tr><td>October 7, 2026</td><td>Invoice</td><td><span class="ico glyphicon glyphicon-save" ng-click="get(1)" data-n="1"></span></td></tr>
<tr><td>September 4, 2026</td><td>Invoice</td><td><span class="ico glyphicon glyphicon-save" ng-click="get(3)" data-n="3"></span></td></tr>
</table>
<script>document.querySelectorAll('.ico').forEach(e => e.addEventListener('click',
  () => { location.href = '/pdf/' + e.dataset.n; }));</script></body></html>"""

# Enbridge: after login, an "Enable MFA" prompt that must be skipped.
MFA = """<html><body><h1>Enable multi-factor authentication</h1>
<p>Multi-factor authentication enhances the security of your account.</p>
<button onclick="location.href='/mfa-skip'">Skip MFA</button>
<button onclick="location.href='/mfa-enable'">Enable MFA</button></body></html>"""

# Toronto Hydro: the first click on Download only prepares the bill; the PDF
# arrives on a second click of the same link.
SECONDCLICK = """<html><body><h1>Account summary</h1><p>Bill date: November 24, 2026</p>
<a id=dl href="#">Download</a>
<script>let n = 0; document.getElementById('dl').addEventListener('click', (e) => {
  e.preventDefault(); n += 1; if (n >= 2) location.href = '/pdf/2'; });</script></body></html>"""

# No date anywhere on the page; it is only printed inside the PDF.
NODATE = """<html><body><h1>Bills</h1><a href="/pdf/2" download>Download PDF</a></body></html>"""


def u_path(path: str) -> str:
    return urllib.parse.urlparse(path).path


def make_handler(mode: str, seen: dict):
    def link(n):
        if mode == "anchor":
            return f'<a href="/pdf/{n}" download>Download PDF</a>'
        # icon button that opens the PDF in a new tab
        return f'<button aria-label="Download bill" onclick="window.open(\'/pdf/{n}\')">&#11015;</button>'

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body, ctype="text/html", code=200, headers=()):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            for k, v in headers:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authed(self):
            return "session=ok" in (self.headers.get("Cookie") or "")

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode()
            form = urllib.parse.parse_qs(raw)
            if u_path(self.path) == "/webapp":
                seen.setdefault("sheet_rows", []).append(json.loads(raw))
                return self._send("", code=302, headers=[("Location", "/webapp-result")])
            seen["email"] = form.get("email", [""])[0]
            if form.get("pw", [""])[0] != "s3cret":
                return self._send(LOGIN.replace("<h1>", "<p>Invalid password</p><h1>"))
            nxt = "/mfa" if mode == "mfa" else "/dash"
            self._send("", code=303, headers=[("Location", nxt), ("Set-Cookie", "session=ok; Path=/")])

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/login":
                return self._send(LOGIN)
            if u.path == "/webapp-result":  # Apps Script answers after a redirect
                return self._send(json.dumps({"ok": True, "status": "added", "row": 41}), "application/json")
            if not self._authed():
                return self._send("", code=303, headers=[("Location", "/login")])
            if u.path == "/mfa":
                return self._send(MFA)
            if u.path == "/mfa-skip":
                seen["skipped_mfa"] = True
                return self._send("", code=303, headers=[("Location", "/dash")])
            if u.path == "/dash":
                return self._send(DASH)
            if u.path == "/account":
                seen["account"] = q["id"][0]
                return self._send(ACCOUNT.format(id=q["id"][0]))
            if u.path == "/bills":
                if mode == "summary":
                    return self._send(SUMMARY)
                if mode == "menu":
                    return self._send(MENU)
                if mode == "iconcol":
                    return self._send(ICONCOL)
                if mode == "secondclick":
                    return self._send(SECONDCLICK)
                if mode == "nodate":
                    return self._send(NODATE)
                return self._send(BILLS.format(l1=link(1), l2=link(2), l3=link(3)))
            if u.path == "/invoices":
                return self._send(BILLS.format(l1=link(1), l2=link(2), l3=link(3)))
            if u.path.startswith("/pdf/"):
                n = u.path.rsplit("/", 1)[1]
                seen["pdf"] = n
                dates = {"1": "October 24, 2026", "2": "November 24, 2026", "3": "September 24, 2026"}
                if mode == "iconcol":
                    dates = {"1": "October 7, 2026", "2": "November 6, 2026", "3": "September 4, 2026"}
                text = (f"bill {n} Bill date: {dates[n]} Billing period: October 30, 2026 to "
                        f"November 28, 2026 Total current charges $105.74 Amount due $105.74")
                return self._send(make_pdf(text), "application/pdf",
                                  headers=[("Content-Disposition", f'attachment; filename="bill{n}.pdf"')])
            self._send("not found", code=404)

    return H


@pytest.fixture
def portal(request):
    seen: dict = {}
    seen["mode"] = request.param
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(request.param, seen))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", seen
    srv.shutdown()


def url_mode(seen: dict) -> str:
    return seen.get("mode", "")


def write_config(tmp_path: Path, url: str) -> Path:
    drive = tmp_path / "My Drive"
    drive.mkdir()
    cfg = tmp_path / "config.toml"
    cfg.write_text(f"""
[drive]
my_drive_path = "{drive}"
folder = "23 Alcester Court/Utilities"
[general]
log_dir = "{tmp_path / 'logs'}"
browser_profile_dir = "{tmp_path / 'profiles'}"
[toronto_hydro]
username = "don@example.com"
keychain_service = "utilauto.test"
file_label = "Toronto Hydro"
login_url = "{url}/login"
address_match = "23 Alcester"
[sheets]
enabled = true
web_app_url = "{url}/webapp"
""")
    return cfg


@pytest.mark.parametrize("portal", ["anchor", "popup", "summary", "menu", "nodate", "iconcol", "mfa", "secondclick"], indirect=True)
def test_fetch_newest_bill(tmp_path, monkeypatch, portal):
    url, seen = portal
    from utilauto import fetch_bills

    from utilauto import sheets

    monkeypatch.setattr(fetch_bills, "get_password", lambda service, account: "s3cret")
    monkeypatch.setattr(sheets, "get_password", lambda service, account: "sheet-token")
    cfg = write_config(tmp_path, url)
    args = ["--config", str(cfg), "--no-notify"]

    try:
        rc = fetch_bills.main(args)
    except Exception as exc:  # no browser available in this environment
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Chromium not installed; set UTILAUTO_BROWSER_PATH")
        raise

    assert rc == 0
    assert seen["email"] == "don@example.com"
    assert seen["account"] == "2"  # the 23 Alcester Court account
    month = date.today().strftime("%Y-%m")
    bill_day = "2026-11-06" if "iconcol" in url_mode(seen) else "2026-11-24"
    saved = tmp_path / "My Drive/23 Alcester Court/Utilities" / month / f"{bill_day} Toronto Hydro.pdf"
    assert saved.read_bytes().startswith(b"%PDF")
    assert b"bill 2" in saved.read_bytes()
    if url_mode(seen) == "mfa":
        assert seen.get("skipped_mfa")

    # One sheet row, matching the Log tab's layout.
    assert len(seen["sheet_rows"]) == 1
    row = seen["sheet_rows"][0]
    assert row["token"] == "sheet-token"
    assert row["utility"] == "Electricity (Toronto Hydro)"
    assert (row["period_start"], row["period_end"]) == ("2026-10-30", "2026-11-28")
    assert row["amount"] == 105.74
    assert row["split"] == 0.35
    assert row["statement"] == date.today().strftime("%b %Y") + " (draft, not sent)"
    assert row["source"] == f"{bill_day} Toronto Hydro.pdf (auto)"
    assert row["notes"] == "Auto-added"

    # Second run in the same month does nothing (no login, no duplicate).
    seen.clear()
    assert fetch_bills.main(args) == 0
    assert "email" not in seen
    assert len(list(saved.parent.glob("*.pdf"))) == 1

    # Forced run logs in (saved session, no form), sees the same bill date, saves nothing new.
    assert fetch_bills.main(args + ["--force"]) == 0
    assert len(list(saved.parent.glob("*.pdf"))) == 1


@pytest.mark.parametrize("portal", ["anchor"], indirect=True)
def test_wrong_password_fails_cleanly(tmp_path, monkeypatch, portal):
    url, _ = portal
    from utilauto import fetch_bills

    monkeypatch.setattr(fetch_bills, "get_password", lambda service, account: "wrong")
    cfg = write_config(tmp_path, url)
    try:
        # No screen in CI for the visible-window retry; that path is tested in test_fallback.py.
        rc = fetch_bills.main(["--config", str(cfg), "--no-notify", "--no-headed-retry"])
    except Exception as exc:
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Chromium not installed")
        raise
    assert rc == 1
    assert list((tmp_path / "logs").glob("*-toronto_hydro.png")), "debug screenshot saved"
