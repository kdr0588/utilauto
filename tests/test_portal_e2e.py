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
import os
import threading
import urllib.parse
from datetime import date
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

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
            form = urllib.parse.parse_qs(self.rfile.read(length).decode())
            seen["email"] = form.get("email", [""])[0]
            if form.get("pw", [""])[0] != "s3cret":
                return self._send(LOGIN.replace("<h1>", "<p>Invalid password</p><h1>"))
            self._send("", code=303, headers=[("Location", "/dash"), ("Set-Cookie", "session=ok; Path=/")])

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            if u.path == "/login":
                return self._send(LOGIN)
            if not self._authed():
                return self._send("", code=303, headers=[("Location", "/login")])
            if u.path == "/dash":
                return self._send(DASH)
            if u.path == "/account":
                seen["account"] = q["id"][0]
                return self._send(ACCOUNT.format(id=q["id"][0]))
            if u.path == "/bills":
                return self._send(BILLS.format(l1=link(1), l2=link(2), l3=link(3)))
            if u.path.startswith("/pdf/"):
                n = u.path.rsplit("/", 1)[1]
                seen["pdf"] = n
                return self._send(f"%PDF-1.4\nbill {n}\n%%EOF".encode(), "application/pdf")
            self._send("not found", code=404)

    return H


@pytest.fixture
def portal(request):
    seen: dict = {}
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(request.param, seen))
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", seen
    srv.shutdown()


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
""")
    return cfg


@pytest.mark.parametrize("portal", ["anchor", "popup"], indirect=True)
def test_fetch_newest_bill(tmp_path, monkeypatch, portal):
    url, seen = portal
    from utilauto import fetch_bills

    monkeypatch.setattr(fetch_bills, "get_password", lambda service, account: "s3cret")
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
    saved = tmp_path / "My Drive/23 Alcester Court/Utilities" / month / "2026-11-24 Toronto Hydro.pdf"
    assert saved.read_bytes().startswith(b"%PDF")
    assert b"bill 2" in saved.read_bytes()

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
        rc = fetch_bills.main(["--config", str(cfg), "--no-notify"])
    except Exception as exc:
        if "Executable doesn't exist" in str(exc):
            pytest.skip("Chromium not installed")
        raise
    assert rc == 1
    assert list((tmp_path / "logs").glob("*-toronto_hydro.png")), "debug screenshot saved"
