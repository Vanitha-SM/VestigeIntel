"""Live lookup code with the network replaced: failures must be reported as failures, never as facts about the site."""
import socket
import urllib.error

import pytest

from vestige import capture, domain_intel


def test_no_address_is_not_reported_as_a_missing_certificate(monkeypatch):
    def gone(*a, **k):
        raise socket.gaierror(11001, "getaddrinfo failed")
    monkeypatch.setattr(socket, "create_connection", gone)
    t = capture.tls_info("nowhere.example")
    assert t["unreachable"] and "missing" not in t
    assert domain_intel.summarise({"tls": t})["tls_checked"] is False

    def refused(*a, **k):
        raise ConnectionRefusedError("refused")
    monkeypatch.setattr(socket, "create_connection", refused)
    assert capture.tls_info("plain.example")["missing"] is True


def test_certificate_falls_back_to_www_and_says_so(monkeypatch):
    monkeypatch.setattr(domain_intel, "tls_info", lambda h: {"issuer": "CA"} if h.startswith("www.") else {"error": "expired", "expired": True})
    t = domain_intel._tls("site.in")
    assert t["host"] == "www.site.in" and t["bare_domain_error"] == "expired" and not t.get("expired")
    monkeypatch.setattr(domain_intel, "tls_info", lambda h: {"error": "expired", "expired": True})
    assert domain_intel._tls("site.in")["expired"] is True


def test_dns_errors_are_kept_apart_from_empty_answers(monkeypatch):
    import dns.resolver

    def resolve(self, name, kind):
        if kind == "MX":
            raise dns.resolver.NoAnswer()
        if kind == "NS":
            raise dns.resolver.LifetimeTimeout(timeout=8, errors=[])
        return ["192.0.2.1"]
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", resolve)
    d = domain_intel._dns("site.in")
    assert d["A"] == ["192.0.2.1"] and d["MX"] == [] and d["errors"] == {"NS": "LifetimeTimeout"}


@pytest.mark.parametrize("again,ok", [(False, True), (True, False)])
def test_registry_rate_limit_is_respected_once(monkeypatch, again, ok):
    calls, waits = [], []

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"status": ["active"]}'

    def urlopen(req, timeout):
        calls.append(req.get_header("User-agent"))
        if len(calls) == 1 or again:
            raise urllib.error.HTTPError(req.full_url, 429, "slow down", {"Retry-After": "7"}, None)
        return Reply()
    monkeypatch.setattr(domain_intel.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(domain_intel.time, "sleep", waits.append)
    if ok:
        assert domain_intel._rdap("site.in")["status"] == ["active"]
    else:
        with pytest.raises(urllib.error.HTTPError):
            domain_intel._rdap("site.in")
    assert len(calls) == 2 and 7 in waits and calls[0] == "rdap-client/1.0"
