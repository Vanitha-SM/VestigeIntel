"""Offline replica sites for the demo. All content is fictional. Run standalone:  python mock_sites/server.py
(run.py starts it automatically when demo_hosts.enabled is true).

Each site exercises a different part of the pipeline; two "kits" are reused across rotated domains so
Kit DNA can link operations that changed their UPI IDs and domains.
"""
from __future__ import annotations

import io
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PORT = 8765


def qr_png(text: str) -> bytes:
    try:
        import zxingcpp
        from PIL import Image
        img = Image.fromarray(zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode).to_image(scale=6))
    except Exception:  # noqa: BLE001 - placeholder when the encoder is missing
        from PIL import Image, ImageDraw
        img = Image.new("L", (198, 198), 255)
        ImageDraw.Draw(img).rectangle([20, 20, 178, 178], outline=0, width=6)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


CSS_KIT_A = "body{font-family:Arial;margin:0;background:#0b1d33;color:#fff}.hdr{background:#f5b301;color:#000;padding:14px}.card{background:#13294b;margin:18px;padding:18px;border-radius:8px}.btn{background:#f5b301;color:#000;padding:10px 18px;display:inline-block}"
CSS_KIT_B = "body{font-family:Verdana;margin:0;background:#fff}.top{background:#6a1b9a;color:#fff;padding:12px}.task{border:1px solid #ccc;margin:12px;padding:12px}.go{background:#6a1b9a;color:#fff;padding:8px}"


def kit_a(brand: str, ret: str, upis: list[str], wallet: str, tg: str, payee: str) -> dict:
    """Investment kit 'A' (same structure/assets on every domain it is deployed to)."""
    home = f"""<!doctype html><html><head><title>{brand} – VIP Trading Desk</title><link rel="icon" href="assets/fav-qp.ico">
<link rel="stylesheet" href="assets/qp-kit.css"><script src="assets/qp-app.js"></script></head><body>
<div class="hdr"><b>{brand}</b> | SEBI registered advisory | 100% safe</div>
<div class="card"><h2>Guaranteed {ret}% daily returns</h2><p>Join 25,000 investors earning daily profit. Double your money in 15 days.
Limited slots – join today only.</p><a class="btn" href="deposit">Deposit now</a> <a class="btn" href="register">Register</a></div>
<div class="card"><p>Support on Telegram: <a href="https://t.me/{tg}">t.me/{tg}</a></p></div>
<div class="card"><form action="register" method="post"><input name="full_name" placeholder="Full name"><input name="mobile" placeholder="Mobile">
<input name="pan_number" placeholder="PAN"><input type="password" name="password"><button>Create account</button></form></div></body></html>"""
    dep = f"""<!doctype html><html><head><title>{brand} – Deposit</title><link rel="stylesheet" href="assets/qp-kit.css"></head><body>
<div class="hdr"><b>{brand}</b> deposit desk</div><div class="card"><h3>Add funds to your trading wallet</h3>
<p>Pay now via UPI to any of: {' , '.join(upis)}</p><p>Scan and pay:</p><img src="qr/{upis[0]}" alt="upi qr scan to pay" class="qr">
<p>Or send USDT (TRC20) to wallet {wallet}</p><p>Send screenshot to your relationship manager within 30 minutes to avoid cancellation.</p></div></body></html>"""
    return {"": home, "deposit": dep, "register": home, "assets/qp-kit.css": CSS_KIT_A, "assets/qp-app.js": "console.log('qp');",
            "_qr": {upis[0]: f"upi://pay?pa={upis[0]}&pn={payee}&cu=INR"}}


def kit_b(brand: str, upi: str, wa: str, paydom: str) -> dict:
    """Part-time task kit 'B'."""
    home = f"""<!doctype html><html><head><title>{brand} – Work From Home Tasks</title><link rel="stylesheet" href="assets/tb-style.css">
<script src="assets/tasks.js"></script></head><body><div class="top">{brand} Part Time Job</div>
<div class="task">Like YouTube videos and rate hotels. Earn Rs 3,000 per day. Salary per day guaranteed.</div>
<div class="task">Prepaid task: deposit Rs 1,000 and get Rs 1,450 back within 1 hour.</div>
<div class="task">Registration fee Rs 199 to UPI {upi}. <a class="go" href="https://{paydom}/pay/{upi}">Pay registration fee</a></div>
<div class="task">Coordinator WhatsApp: <a href="https://wa.me/91{wa}">+91 {wa}</a></div>
<div class="task"><form action="apply"><input name="name"><input name="mobile"><input name="upi_id"><button>Apply</button></form></div></body></html>"""
    return {"": home, "apply": home, "assets/tb-style.css": CSS_KIT_B, "assets/tasks.js": "var t=1;"}


# The same investment site later on: new UPI IDs and payee, as happens when an operation rotates its accounts.
LATER = {"quickprofit": kit_a("QuickProfit Trade", 8, ["qpsettle41@axl", "profitcell21@okaxis"], "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "quickprofit_vip", "Imran Sheikh")}
changed = False            # switched by the "change a demo site" button on the monitoring page

SITES: dict[str, dict] = {
    "telegram": {
        "": "<html><head><title>Channel not found</title></head><body><p>This channel does not exist in the demo.</p></body></html>",
        "quickprofit_vip": """<!doctype html><html><head><title>QuickProfit VIP – channel preview</title></head><body>
<h2>QuickProfit VIP Signals</h2><p>@quickprofit_vip · 12 480 subscribers</p>
<div class="post"><p>Today's VIP group result: guaranteed 8% daily returns. Slots close tonight.</p></div>
<div class="post"><p>New members: open an account at <a href="https://quickprofit-trade.xyz/register">quickprofit-trade.xyz</a> and deposit Rs 5,000 to start trading.</p></div>
<div class="post"><p>Deposit desk UPI id: qpdesk77@ybl. Send the payment screenshot to the admin within 30 minutes.</p></div></body></html>""",
    },
    "quickprofit": kit_a("QuickProfit Trade", 8, ["qpdesk77@ybl", "profitcell21@okaxis"], "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "quickprofit_vip", "Ramesh Kumar"),
    "quickprofit-v2": kit_a("QuickProfit Trade Pro", 9, ["qpro.desk5@paytm", "vipfunds88@ibl"], "TXk3rC5mHq7zUeW8bN2pLsV9yJd4fGa6Qe", "quickprofit_pro", "Sundar Traders"),
    "taskhub": kit_b("TaskHub", "taskhubfee@ybl", "9123456789", "pay.taskhub-secure.online"),
    "taskhub-v2": kit_b("TaskHub Earn", "earnhub.fee@axl", "9234567801", "secure-pay-hub.online"),
    "sbi-kyc": {
        "": """<!doctype html><html><head><title>SBI Online – KYC Update</title><link rel="stylesheet" href="css/sbi.css"></head><body>
<h2>State Bank of India – Net Banking KYC Update</h2><p>Your account will be blocked within 24 hours. Complete KYC update immediately.</p>
<form action="verify" method="post"><input name="userid" placeholder="Username / Customer ID"><input type="password" name="password" placeholder="Password">
<input name="pan_no" placeholder="PAN number"><input name="otp" placeholder="Enter OTP"><input name="card_number" placeholder="Debit card number">
<button>Verify</button></form><p>Helpline: 1800 1234 2100</p></body></html>""",
        "verify": "<html><head><title>SBI</title></head><body><p>Processing... do not close.</p><form><input name='otp' placeholder='OTP'><input name='mpin' type='password'></form></body></html>",
        "css/sbi.css": "body{font-family:Arial}",
    },
    "tnpolice-refund": {
        "": "__REDIRECT__claim",
        "claim": """<!doctype html><html><head><title>Tamil Nadu Police – Cyber Crime Refund Cell</title></head><body>
<h1>Tamil Nadu Police – Cyber Crime Wing</h1><h3>Government of India approved refund portal</h3>
<p>Your lost amount has been recovered. Refund will be credited after verification. Pay the processing fee of Rs 499 immediately to avoid cancellation.</p>
<form action="pay-fee"><input name="name"><input name="mobile"><input name="aadhaar_number" placeholder="Aadhaar"><input name="account_number" placeholder="Bank account number">
<input name="ifsc"><button>Submit</button></form><p>Officer contact on WhatsApp: <a href="https://wa.me/919345612780">9345612780</a></p>
<a href="pay-fee">Pay processing fee</a></body></html>""",
        "pay-fee": """<html><head><title>Refund processing fee</title></head><body><h3>Processing fee Rs 499</h3><p>Pay to UPI id refunddesk.tn@ybl</p>
<img src="qr/refunddesk.tn@ybl" alt="scan to pay"><p>Or bank transfer to A/c no 50100234567890 IFSC HDFC0001234, account name M Murugan.</p></body></html>""",
        "_qr": {"refunddesk.tn@ybl": "upi://pay?pa=refunddesk.tn@ybl&pn=M%20Murugan&am=499"},
    },
    "instaloan": {
        "": """<!doctype html><html><head><title>InstaLoan Now – Instant loan without CIBIL</title></head><body><h2>Instant loan approved in 5 minutes</h2>
<p>No CIBIL check. Loan approved. Pay processing fee and insurance charges to receive disbursal.</p>
<p>Processing fee: transfer to A/c no 3344556677889 IFSC SBIN0004321 (account holder name: Vignesh R).</p>
<a href="files/instaloan.apk">Download app (instaloan.apk)</a> <a href="apply">Apply now</a>
<form action="apply"><input name="name"><input name="aadhaar"><input name="pan"><input name="mobile"><button>Apply</button></form></body></html>""",
        "apply": "<html><head><title>Apply</title></head><body><p>Upload documents</p><form><input name='aadhaar'><input name='pan'></form></body></html>",
    },
    "info-portal": {
        "": """<!doctype html><html><head><title>Shared Info Portal – Free classifieds</title></head><body><h2>Free classified ads</h2>
<p>Post and browse rental, job and loan advertisements. We do not verify advertisers. Report misuse to abuse@shared-info-portal.in.</p>
<ul><li>2BHK for rent – Adyar</li><li>Part time data entry</li><li>Personal loan agents</li></ul></body></html>""",
    },
    "shop": {
        "": """<!doctype html><html><head><title>Amazon Festive Deals – Big Sale</title><link rel="stylesheet" href="s/shop.css"></head><body>
<h2>Amazon Great Festive Sale – 90% off</h2><p>iPhone 15 at Rs 9,999. Offer valid today only. Cash on delivery not available.</p>
<a href="checkout">Buy now</a></body></html>""",
        "checkout": """<html><head><title>Checkout</title></head><body><h3>Secure checkout</h3><form action="process" method="post">
<input name="card_number" placeholder="Card number"><input name="expiry" placeholder="MM/YY"><input name="cvv" placeholder="CVV">
<button>Pay now</button></form><p>Or pay with Amazon gift card / Google Play card code.</p></body></html>""",
        "s/shop.css": "body{font-family:sans-serif}",
    },
    "cloak": {"": "__CLOAK__"},
    "captcha": {"": "<html><head><title>Attention Required!</title></head><body><h2>Verify you are human</h2><div class='cf-challenge'>Checking your browser...</div></body></html>"},
    "expired": {"": "<html><head><title>Domain expired</title></head><body><h1>This domain has expired</h1><p>Renew this domain or buy this domain today.</p></body></html>"},
}
CLOAK_DESKTOP = "<html><head><title>Coming soon</title></head><body><p>Coming soon.</p></body></html>"
CLOAK_MOBILE = """<!doctype html><html><head><title>Rewards – Claim your prize</title></head><body><h2>Congratulations! You have won Rs 25,000</h2>
<p>Pay a refundable claim fee of Rs 250 within 10 minutes. Pay now to UPI prizeclaim.desk@okaxis</p>
<img src="qr/prizeclaim.desk@okaxis" alt="upi qr"><script>setTimeout(function(){window.location.href='claim'},60000)</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    server_version = "MockReplica/1.0"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        parts = path.strip("/").split("/", 1)
        site = parts[0] if parts and parts[0] else ""
        rest = parts[1] if len(parts) > 1 else ""
        if site not in SITES:
            return self._send(404, b"<html><body>Not found</body></html>")
        if not path.startswith(f"/{site}/") and path != f"/{site}/":
            return self._send(301, b"", extra={"Location": f"/{site}/" + rest})
        pages = LATER[site] if changed and site in LATER else SITES[site]
        if rest.startswith("qr/"):
            upi = rest[3:]
            payload = (pages.get("_qr") or {}).get(upi) or (f"upi://pay?pa={upi}" if site == "cloak" else None)
            if payload:
                return self._send(200, qr_png(payload), "image/png")
            return self._send(404, b"no qr")
        body = pages.get(rest)
        if body is None and rest.endswith(".ico"):
            return self._send(200, b"\x00\x00\x01\x00", "image/x-icon")
        if body is None and rest.endswith(".apk"):
            return self._send(403, b"<html><body>Access denied</body></html>")
        if body is None:
            body = pages.get("")
        if body == "__CLOAK__":
            ua = self.headers.get("User-Agent", "")
            body = CLOAK_MOBILE if ("Mobile" in ua or "Android" in ua) else CLOAK_DESKTOP
        if isinstance(body, str) and body.startswith("__REDIRECT__"):
            return self._send(302, b"", extra={"Location": f"/{site}/" + body[len("__REDIRECT__"):]})
        if site == "captcha":
            return self._send(403, body.encode())
        ctype = "text/css" if rest.endswith(".css") else "application/javascript" if rest.endswith(".js") else "text/html; charset=utf-8"
        return self._send(200, body.encode("utf-8"), ctype)

    def do_POST(self):
        self._send(405, b"read-only replica")


def serve(port: int = PORT) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    print(f"Mock replica sites on http://127.0.0.1:{p}/  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", p), Handler).serve_forever()
