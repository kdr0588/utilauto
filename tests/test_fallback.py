from types import SimpleNamespace

from utilauto import fetch_bills
from utilauto.keychain import KeychainError
from utilauto.providers.base import LoginError

CFG = SimpleNamespace(headed_retry=True)


def args(**kw):
    base = dict(headed=False, no_headed_retry=False)
    base.update(kw)
    return SimpleNamespace(**base)


def fake(outcomes, calls):
    def run_provider(pw, key, cfg, base, today, a, headed=False):
        calls.append(headed)
        out = outcomes.pop(0)
        if isinstance(out, Exception):
            raise out
        return out
    return run_provider


def run(monkeypatch, outcomes, a=None, cfg=CFG):
    calls = []
    monkeypatch.setattr(fetch_bills, "run_provider", fake(list(outcomes), calls))
    result = fetch_bills.run_with_fallback(None, "toronto_hydro", "Toronto Hydro", cfg, None, None, a or args())
    return result, calls


def test_headless_success_no_retry(monkeypatch):
    result, calls = run(monkeypatch, [("Toronto Hydro", "saved", "x.pdf")])
    assert calls == [False]
    assert result == ("Toronto Hydro", "saved", "x.pdf")


def test_retries_in_visible_window(monkeypatch):
    result, calls = run(monkeypatch, [LoginError("blocked"), ("Toronto Hydro", "saved", "x.pdf")])
    assert calls == [False, True]
    assert result[1] == "saved" and "visible browser window" in result[2]


def test_both_fail(monkeypatch):
    result, calls = run(monkeypatch, [LoginError("a"), RuntimeError("no PDF")])
    assert calls == [False, True]
    assert result == ("Toronto Hydro", "failed", "no PDF")


def test_no_retry_for_keychain(monkeypatch):
    result, calls = run(monkeypatch, [KeychainError("no password")])
    assert calls == [False]
    assert result[1] == "failed"


def test_retry_can_be_turned_off(monkeypatch):
    _, calls = run(monkeypatch, [LoginError("x")], a=args(no_headed_retry=True))
    assert calls == [False]
    _, calls = run(monkeypatch, [LoginError("x")], cfg=SimpleNamespace(headed_retry=False))
    assert calls == [False]
    _, calls = run(monkeypatch, [LoginError("x")], a=args(headed=True))
    assert calls == [True]
