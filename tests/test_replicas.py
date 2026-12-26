"""The demo's replica sites: invented, labelled, local, and unable to send or store anything."""
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from mock_sites import server

REAL = re.compile(r"\b(sbi|state bank|hdfc|icici|axis bank|amazon|flipkart|google|youtube|whatsapp|telegram|paytm|phonepe|gpay|sebi|rbi|cibil|iphone|tamil ?nadu|tnpolice|government of india)\b|@ok\w+|@paytm", re.I)


@pytest.fixture(scope="module")
def base():
    httpd = server.serve(0)
    assert httpd.server_address[0] == "127.0.0.1"
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def get(url, **kw):
    try:
        with urllib.request.urlopen(urllib.request.Request(url, **kw), timeout=5) as r:
            return r.status, r.headers, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8", "replace")


PAGES = [(site, path) for site, pages in server.SITES.items() for path in pages if path != "_qr" and not path.startswith("assets/")]


@pytest.mark.parametrize("site,path", PAGES)
@pytest.mark.parametrize("agent", ["Desktop", "Android Mobile"])
def test_every_page_is_labelled_and_names_nobody_real(base, site, path, agent):
    _, headers, html = get(f"{base}/{site}/{path}", headers={"User-Agent": agent})
    css = re.search(r'href="(assets/[\w-]+\.css)"', html).group(1)
    status, _, style = get(f"{base}/{site}/{css}")
    assert status == 200 and "DEMO REPLICA" in style and "DEMO REPLICA" in html
    shown = re.sub(r"https://wa\.me/", "", html)                     # chat links are the evidence; they are switched off in the page
    assert not REAL.search(shown), REAL.search(shown)
    assert "<img" not in html or not re.search(r'<img[^>]+src="(?!qr/)', html)      # the only images are QR codes drawn here
    assert "form-action 'none'" in headers["Content-Security-Policy"] and headers["Cache-Control"] == "no-store"


def test_nothing_is_accepted_or_kept(base, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    status, _, body = get(f"{base}/neithal-kyc/verify", data=b"password=secret")
    assert status == 405 and "secret" not in body and not list(tmp_path.iterdir())
    assert "secret" not in get(f"{base}/refund-cell/pay-fee?name=secret")[2]
    assert "preventDefault" in get(f"{base}/neithal-kyc/assets/nb-online.js")[2]


def test_the_demo_names_no_address_or_handle_on_a_real_messaging_platform():
    from openpyxl import load_workbook
    root = Path(__file__).resolve().parent.parent
    cells = [str(c.value) for ws in load_workbook(root / "sample_data/ncrp_sample.xlsx") for row in ws.iter_rows() for c in row if c.value]
    text = "\n".join(cells + [(root / f).read_text(encoding="utf-8-sig") for f in ("sample_data/ncrp_sample.csv", "mock_sites/server.py")])
    assert "tarang.example/quickprofit_vip" in text and not re.search(r"\bt(elegram)?\.me/|telegram (channel|id|handle)?\s*@", text, re.I)
