import http.server
import json
import threading

import pytest

from utilauto.config import SheetsConfig
from utilauto.sheets import SheetsError, log_bill


def serve(body: bytes, ctype: str):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/exec"


@pytest.mark.parametrize("body,ctype,match", [
    (b"<html>Sign in to Google</html>", "text/html", "Unexpected reply"),
    (json.dumps({"ok": False, "error": "bad token"}).encode(), "application/json", "bad token"),
])
def test_log_bill_errors(body, ctype, match):
    srv, url = serve(body, ctype)
    try:
        with pytest.raises(SheetsError, match=match):
            log_bill({"utility": "x"}, SheetsConfig(enabled=True, web_app_url=url), token="t")
    finally:
        srv.shutdown()


def test_log_bill_needs_url():
    with pytest.raises(SheetsError, match="web_app_url"):
        log_bill({}, SheetsConfig(enabled=True), token="t")
