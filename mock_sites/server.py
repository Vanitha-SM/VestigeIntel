"""Offline replica sites for the demo. Every business, bank, office and person here is invented. Run standalone:  python mock_sites/server.py
(run.py starts it automatically when demo_hosts.enabled is true).

Each site exercises a different part of the pipeline; two "kits" are reused across rotated domains so
Kit DNA can link operations that changed their UPI IDs and domains.

Safety: served on 127.0.0.1 only. Every page shows a DEMO REPLICA banner. Forms send nothing (blocked in the page, by the
Content-Security-Policy, and by the server, which refuses POST and keeps no log); links to other hosts are switched off.
The banner comes from each site's own stylesheet, so it is on every screen and screenshot but is not part of the page text
that the rules and the model read.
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


BANNER = """
body::before{content:"DEMO REPLICA \\2014  invented site for a police software demonstration. Nothing typed here is sent or saved.";display:block;position:sticky;top:0;z-index:99;background:#c1121f;color:#fff;font:700 15px/1.4 Arial,sans-serif;text-align:center;padding:9px 12px;letter-spacing:.02em}
.qr{display:block;width:180px;height:180px;background:#fff;padding:8px;border-radius:8px}
.qrbox::after{content:"Demo QR code \\2014  do not scan or pay";display:block;color:#c1121f;background:#fff;font:700 13px Arial,sans-serif;padding:4px 8px;width:196px;box-sizing:border-box;text-align:center;border-radius:0 0 8px 8px}
.demo-note{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#111;color:#fff;padding:12px 18px;border-radius:8px;font:14px Arial,sans-serif;z-index:100}
"""
GUARD = """
(function () {
  function note(text) { var d = document.createElement("div"); d.className = "demo-note"; d.textContent = text; document.body.appendChild(d); setTimeout(function () { d.remove(); }, 3000); }
  document.addEventListener("submit", function (e) { e.preventDefault(); e.target.reset(); note("Demo replica: nothing was sent or saved."); }, true);
  document.addEventListener("click", function (e) { var a = e.target.closest && e.target.closest("a"); if (a && a.host !== location.host) { e.preventDefault(); note("Demo replica: links to other sites are switched off."); } }, true);
})();
"""
BASE = "*{box-sizing:border-box}body{margin:0;font-family:'Segoe UI',Arial,sans-serif;line-height:1.5}a{text-decoration:none}input,button{font:inherit}.wrap{max-width:1040px;margin:0 auto;padding:0 20px}"


def doc(title: str, name: str, body: str, icon: str = "", script: str = "") -> str:
    """One page. `name` is the site's own stylesheet and script, so unrelated sites share no files."""
    return (f'<!doctype html><html lang="en"><!-- DEMO REPLICA: invented site, not a real organisation --><head><title>{title}</title>'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">{icon}<link rel="stylesheet" href="assets/{name}.css">'
            f'<script src="assets/{name}.js" defer></script></head><body>{body}{script}</body></html>')


def files(name: str, css: str) -> dict:
    return {f"assets/{name}.css": BASE + css + BANNER, f"assets/{name}.js": GUARD}


CSS_KIT_A = (".hdr{background:#0d1626;border-bottom:1px solid #22304a;color:#e8eefc;padding:14px 0}.hdr .wrap{display:flex;align-items:center;gap:22px}.logo{font-weight:800;font-size:20px;color:#f5b301}"
             ".hdr span{color:#8fa3c7;font-size:13px}body{background:#0a111f;color:#e8eefc}.hero{padding:46px 0 30px;background:linear-gradient(120deg,#0f1e3a,#0a111f)}.hero .wrap{display:grid;grid-template-columns:1.2fr 1fr;gap:34px;align-items:center}"
             ".hero h2{font-size:38px;line-height:1.15;margin:0 0 12px}.btn{display:inline-block;background:#f5b301;color:#151515;font-weight:700;padding:11px 20px;border-radius:7px;margin:10px 8px 0 0;border:0}"
             ".chart{height:210px;border-radius:12px;background:linear-gradient(180deg,rgba(33,196,126,.35),rgba(33,196,126,0)),#0f1a30;clip-path:polygon(0 82%,12% 70%,24% 76%,38% 52%,52% 58%,66% 34%,80% 38%,100% 6%,100% 100%,0 100%)}"
             ".cols{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin:26px 0}.card{background:#101b31;border:1px solid #22304a;border-radius:12px;padding:20px;margin:16px 0}.plan b{display:block;font-size:26px;color:#21c47e}"
             ".card input{display:block;width:100%;margin:8px 0;padding:11px;border-radius:7px;border:1px solid #2b3d5e;background:#0a111f;color:#fff}.card a{color:#f5b301}.card a.btn{color:#151515}@media(max-width:700px){.hero .wrap,.cols{grid-template-columns:1fr}}")
CSS_KIT_B = ("body{background:#f4f1fa;color:#2a2140}.top{background:linear-gradient(90deg,#6a1b9a,#9c4dcc);color:#fff;padding:18px 0;font-size:21px;font-weight:800}.task{background:#fff;border-radius:14px;box-shadow:0 2px 10px rgba(80,40,120,.12);margin:14px 0;padding:18px 20px}"
             ".wrap{max-width:760px}.task h3{margin:0 0 6px}.pill{background:#e6f7ec;color:#177245;border-radius:20px;padding:3px 11px;font-size:13px;font-weight:700}.go{background:#6a1b9a;color:#fff;font-weight:700;padding:10px 18px;border-radius:9px;display:inline-block;border:0;margin-top:8px}"
             ".grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}.grid .task{margin:0}.task input{display:block;width:100%;padding:11px;margin:8px 0;border:1px solid #d5c9e6;border-radius:9px}")


def kit_a(brand: str, ret: int, upis: list[str], wallet: str, tg: str, payee: str) -> dict:
    """Investment kit 'A' (same structure/assets on every domain it is deployed to)."""
    icon = '<link rel="icon" href="assets/fav-qp.ico">'
    top = f'<div class="hdr"><div class="wrap"><b class="logo">{brand}</b> <span>Registered advisory | 100% safe</span></div></div>'
    home = doc(f"{brand} – VIP Trading Desk", "qp-kit", f"""{top}
<div class="hero"><div class="wrap"><div><h2>Guaranteed {ret}% daily returns</h2><p>Join 25,000 investors earning daily profit. Double your money in 15 days.
Limited slots – join today only.</p><a class="btn" href="deposit">Deposit now</a> <a class="btn" href="register">Register</a></div><div class="chart"></div></div></div>
<div class="wrap"><div class="cols"><div class="card plan">Starter plan <b>₹5,000</b> Daily payout</div><div class="card plan">Gold plan <b>₹25,000</b> Daily payout</div><div class="card plan">VIP plan <b>₹1,00,000</b> Personal manager</div></div>
<div class="card"><p>Support channel: <a href="https://tarang.example/{tg}">tarang.example/{tg}</a></p></div>
<div class="card"><h3>Open your trading account</h3><form action="register" method="post" autocomplete="off"><input name="full_name" placeholder="Full name"><input name="mobile" placeholder="Mobile">
<input name="pan_number" placeholder="PAN"><input type="password" name="password" placeholder="Password"><button class="btn">Create account</button></form></div></div>""", icon)
    dep = doc(f"{brand} – Deposit", "qp-kit", f"""{top}
<div class="wrap"><div class="card"><h3>Add funds to your trading wallet</h3>
<p>Pay now via UPI to any of: {' , '.join(upis)}</p><p>Scan and pay:</p><div class="qrbox"><img src="qr/{upis[0]}" alt="upi qr scan to pay" class="qr"></div>
<p>Or send USDT (TRC20) to wallet {wallet}</p><p>Send screenshot to your relationship manager within 30 minutes to avoid cancellation.</p></div></div>""", icon)
    return {"": home, "deposit": dep, "register": home, **files("qp-kit", CSS_KIT_A), "_qr": {upis[0]: f"upi://pay?pa={upis[0]}&pn={payee}&cu=INR"}}


def kit_b(brand: str, upi: str, wa: str, paydom: str) -> dict:
    """Part-time task kit 'B'."""
    home = doc(f"{brand} – Work From Home Tasks", "tb-tasks", f"""<div class="top"><div class="wrap">{brand} Part Time Job</div></div><div class="wrap">
<div class="task"><span class="pill">Hiring now</span><h3>Like videos and rate hotels</h3>Earn Rs 3,000 per day. Salary per day guaranteed.</div>
<div class="grid"><div class="task"><h3>Video task</h3>Rs 50 for each like</div><div class="task"><h3>Rating task</h3>Rs 120 for each hotel</div></div>
<div class="task"><h3>Prepaid task</h3>Deposit Rs 1,000 and get Rs 1,450 back within 1 hour.</div>
<div class="task"><h3>Join today</h3>Registration fee Rs 199 to UPI {upi}. <a class="go" href="https://{paydom}/pay/{upi}">Pay registration fee</a></div>
<div class="task">Your coordinator: <a href="https://wa.me/91{wa}">+91 {wa}</a></div>
<div class="task"><form action="apply" autocomplete="off"><input name="name" placeholder="Name"><input name="mobile" placeholder="Mobile"><input name="upi_id" placeholder="Your UPI ID"><button class="go">Apply</button></form></div></div>""")
    return {"": home, "apply": home, **files("tb-tasks", CSS_KIT_B)}


CSS_BANK = ("body{background:#eef3f4;color:#17323a}.bar{background:#00545f;color:#fff;padding:16px 0;font-size:20px;font-weight:700}.sub{background:#013f48;color:#bfe3e6;font-size:13px;padding:7px 0}.warn{background:#fff3cd;border-left:0;border:1px solid #e9cf7a;padding:12px 16px;border-radius:8px;margin:22px 0}"
            ".box{background:#fff;border-radius:12px;box-shadow:0 2px 14px rgba(0,60,70,.14);padding:26px;max-width:460px;margin:0 auto 40px}.box input{display:block;width:100%;padding:11px;margin:10px 0;border:1px solid #b7cdd1;border-radius:7px}.box button{width:100%;background:#00545f;color:#fff;border:0;border-radius:7px;padding:12px;font-weight:700}")
CSS_REFUND = ("body{background:#f3f4f8;color:#1d2433}.bar{background:#26324d;color:#fff;padding:20px 0}.bar h1{font-size:24px;margin:0}.bar h3{font-size:14px;font-weight:400;color:#c9d2e6;margin:4px 0 0}.strip{background:#d8a02c;height:6px}.box{background:#fff;border:1px solid #d6dae6;border-radius:10px;padding:24px;margin:24px 0}"
              ".ok{background:#e5f5ea;border:1px solid #a9d8b8;border-radius:8px;padding:14px}.box input{display:block;width:100%;max-width:460px;padding:10px;margin:9px 0;border:1px solid #bcc4d6;border-radius:6px}.act{display:inline-block;background:#26324d;color:#fff;border:0;border-radius:6px;padding:11px 20px;margin-top:8px}")
CSS_LOAN = ("body{background:#fff7f0;color:#3b2416}.nav{background:#fff;border-bottom:1px solid #f0dccb;padding:14px 0;font-weight:800;font-size:20px;color:#e4572e}.promo{background:linear-gradient(120deg,#e4572e,#f7a541);color:#fff;border-radius:18px;padding:34px;margin:24px 0}.promo h2{font-size:32px;margin:0 0 8px}"
            ".steps{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}.steps li{list-style:none;background:#fff;border-radius:12px;padding:16px}.steps{padding:0}.panel{background:#fff;border-radius:12px;padding:20px;margin:16px 0}.panel input{display:block;width:100%;padding:11px;margin:8px 0;border:1px solid #ecd3c0;border-radius:8px}.cta{display:inline-block;background:#e4572e;color:#fff;border:0;border-radius:8px;padding:11px 18px;margin:6px 6px 0 0;font-weight:700}")
CSS_ADS = ("body{background:#f7f7f5;color:#333}header{background:#2f6f4f;color:#fff;padding:16px 0}header h2{margin:0;font-size:22px}ul{padding:0;display:grid;grid-template-columns:repeat(3,1fr);gap:14px}li{list-style:none;background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px}li::before{content:'';display:block;height:90px;border-radius:6px;background:linear-gradient(135deg,#cfe3d6,#eef3ea);margin-bottom:10px}")
CSS_SHOP = ("body{background:#f2f4f7;color:#1c2430}.head{background:#5b2be0;color:#fff;padding:14px 0;font-weight:800;font-size:21px}.sale{background:linear-gradient(100deg,#ff5a5f,#ffb347);color:#fff;border-radius:16px;padding:30px;margin:22px 0}.sale h2{margin:0;font-size:32px}.items{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}"
            ".item{background:#fff;border-radius:12px;padding:16px}.pic{height:150px;border-radius:9px;background:linear-gradient(145deg,#d9d2f7,#f6f3ff);margin-bottom:10px}.item s{color:#8a93a3}.buy{display:inline-block;background:#5b2be0;color:#fff;border:0;border-radius:8px;padding:10px 18px;margin-top:10px;font-weight:700}.pay{background:#fff;border-radius:12px;max-width:420px;margin:28px auto;padding:24px}.pay input{display:block;width:100%;padding:11px;margin:9px 0;border:1px solid #ccd3de;border-radius:7px}")
CSS_CHANNEL = ("body{background:#dfe9e2;color:#1e2b24}.wrap{max-width:620px}.chan{background:#fff;border-radius:12px;padding:18px;margin:18px 0}.chan h2{margin:0}.post{background:#fff;border-radius:12px 12px 12px 3px;padding:12px 16px;margin:10px 0;max-width:520px;box-shadow:0 1px 3px rgba(0,0,0,.12)}")
CSS_WIN = ("body{background:radial-gradient(circle at 50% 20%,#ffe08a,#ff7b54);color:#3a1602;text-align:center;min-height:100vh}.win{background:#fff;border-radius:18px;margin:34px auto;max-width:440px;padding:28px}.win h2{font-size:27px}.qrbox{width:196px;margin:0 auto}")
CSS_PLAIN = "body{background:#fafafa;color:#444;text-align:center}main{padding:90px 20px}h1,h2{font-weight:600}"

# The same investment site later on: new UPI IDs and payee, as happens when an operation rotates its accounts.
LATER = {"quickprofit": kit_a("QuickProfit Trade", 8, ["qpsettle41@axl", "profitcell21@ibl"], "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "quickprofit_vip", "Imran Sheikh")}
changed = False            # switched by the "change a demo site" button on the monitoring page

SITES: dict[str, dict] = {
    "tarang": {
        "": doc("Channel not found", "chan", "<main><p>This channel does not exist in the demo.</p></main>"),
        "quickprofit_vip": doc("QuickProfit VIP – Tarang channel preview", "chan", """<div class="wrap"><div class="chan"><h2>QuickProfit VIP Signals</h2><p>@quickprofit_vip · 12 480 subscribers</p></div>
<div class="post"><p>Today's VIP group result: guaranteed 8% daily returns. Slots close tonight.</p></div>
<div class="post"><p>New members: open an account at <a href="https://quickprofit-trade.xyz/register">quickprofit-trade.xyz</a> and deposit Rs 5,000 to start trading.</p></div>
<div class="post"><p>Deposit desk UPI id: qpdesk77@ybl. Send the payment screenshot to the admin within 30 minutes.</p></div></div>"""),
        **files("chan", CSS_CHANNEL),
    },
    "quickprofit": kit_a("QuickProfit Trade", 8, ["qpdesk77@ybl", "profitcell21@ibl"], "TQn9Y2khEsLJW1ChVWFMSMeRDow5KcbLSE", "quickprofit_vip", "Ramesh Kumar"),
    "quickprofit-v2": kit_a("QuickProfit Trade Pro", 9, ["qpro.desk5@axl", "vipfunds88@ibl"], "TXk3rC5mHq7zUeW8bN2pLsV9yJd4fGa6Qe", "quickprofit_pro", "Sundar Traders"),
    "taskhub": kit_b("TaskHub", "taskhubfee@ybl", "9123456789", "pay.taskhub-secure.online"),
    "taskhub-v2": kit_b("TaskHub Earn", "earnhub.fee@axl", "9234567801", "secure-pay-hub.online"),
    "neithal-kyc": {
        "": doc("Neithal Bank Online – KYC Update", "nb-online", """<div class="bar"><div class="wrap">Neithal Bank</div></div><div class="sub"><div class="wrap">Personal banking</div></div><div class="wrap">
<h2>Neithal Bank – Net Banking KYC Update</h2><p class="warn">Your account will be blocked within 24 hours. Complete KYC update immediately.</p>
<form class="box" action="verify" method="post" autocomplete="off"><input name="userid" placeholder="Username / Customer ID"><input type="password" name="password" placeholder="Password">
<input name="pan_no" placeholder="PAN number"><input name="otp" placeholder="Enter OTP"><input name="card_number" placeholder="Debit card number">
<button>Verify</button></form><p>Helpline: 1800 000 0000</p></div>"""),
        "verify": doc("Neithal Bank", "nb-online", '<div class="wrap"><p>Processing... do not close.</p><form class="box" autocomplete="off"><input name="otp" placeholder="OTP"><input name="mpin" type="password" placeholder="MPIN"></form></div>'),
        **files("nb-online", CSS_BANK),
    },
    "refund-cell": {
        "": "__REDIRECT__claim",
        "claim": doc("Maruthanila State Police – Cyber Crime Refund Cell", "refund", """<div class="bar"><div class="wrap"><h1>Maruthanila State Police – Cyber Crime Wing</h1><h3>Government approved refund portal</h3></div></div><div class="strip"></div><div class="wrap"><div class="box">
<p class="ok">Your lost amount has been recovered. Refund will be credited after verification. Pay the processing fee of Rs 499 immediately to avoid cancellation.</p>
<form action="pay-fee" autocomplete="off"><input name="name" placeholder="Name"><input name="mobile" placeholder="Mobile"><input name="aadhaar_number" placeholder="Aadhaar"><input name="account_number" placeholder="Bank account number">
<input name="ifsc" placeholder="IFSC"><button class="act">Submit</button></form><p>Officer contact: <a href="https://wa.me/919345612780">9345612780</a></p>
<a class="act" href="pay-fee">Pay processing fee</a></div></div>"""),
        "pay-fee": doc("Refund processing fee", "refund", """<div class="wrap"><div class="box"><h3>Processing fee Rs 499</h3><p>Pay to UPI id refunddesk.cell@ybl</p>
<div class="qrbox"><img class="qr" src="qr/refunddesk.cell@ybl" alt="scan to pay"></div><p>Or bank transfer to A/c no 50100234567890 IFSC NTHB0001234, account name M Murugan.</p></div></div>"""),
        "_qr": {"refunddesk.cell@ybl": "upi://pay?pa=refunddesk.cell@ybl&pn=M%20Murugan&am=499"},
        **files("refund", CSS_REFUND),
    },
    "instaloan": {
        "": doc("InstaLoan Now – Instant loan without credit check", "il-app", """<div class="nav"><div class="wrap">InstaLoan Now</div></div><div class="wrap"><div class="promo"><h2>Instant loan approved in 5 minutes</h2>
<p>No credit score check. Loan approved. Pay processing fee and insurance charges to receive disbursal.</p></div>
<ul class="steps"><li>1. Share your details</li><li>2. Pay the charges</li><li>3. Receive the money</li></ul>
<div class="panel"><p>Processing fee: transfer to A/c no 3344556677889 IFSC NTHB0004321 (account holder name: Vignesh R).</p>
<a class="cta" href="files/instaloan.apk">Download app (instaloan.apk)</a> <a class="cta" href="apply">Apply now</a></div>
<div class="panel"><form action="apply" autocomplete="off"><input name="name" placeholder="Name"><input name="aadhaar" placeholder="Aadhaar"><input name="pan" placeholder="PAN"><input name="mobile" placeholder="Mobile"><button class="cta">Apply</button></form></div></div>"""),
        "apply": doc("Apply", "il-app", '<div class="wrap"><div class="panel"><p>Upload documents</p><form autocomplete="off"><input name="aadhaar" placeholder="Aadhaar"><input name="pan" placeholder="PAN"></form></div></div>'),
        **files("il-app", CSS_LOAN),
    },
    "info-portal": {
        "": doc("Shared Info Portal – Free classifieds", "ads", """<header><div class="wrap"><h2>Free classified ads</h2></div></header><div class="wrap">
<p>Post and browse rental, job and loan advertisements. We do not verify advertisers. Report misuse to abuse@shared-info-portal.in.</p>
<ul><li>2BHK for rent – Adyar</li><li>Part time data entry</li><li>Personal loan agents</li></ul></div>"""),
        **files("ads", CSS_ADS),
    },
    "shop": {
        "": doc("Zuvano Festive Deals – Big Sale", "shop", """<div class="head"><div class="wrap">Zuvano</div></div><div class="wrap"><div class="sale"><h2>Zuvano Great Festive Sale – 90% off</h2><p>Offer valid today only. Cash on delivery not available.</p></div>
<div class="items"><div class="item"><div class="pic"></div>Nivora X5 phone at Rs 9,999 <s>Rs 89,999</s><br><a class="buy" href="checkout">Buy now</a></div>
<div class="item"><div class="pic"></div>Nivora Buds at Rs 499 <s>Rs 6,999</s><br><a class="buy" href="checkout">Buy now</a></div>
<div class="item"><div class="pic"></div>Tarang 55 inch TV at Rs 7,499 <s>Rs 64,999</s><br><a class="buy" href="checkout">Buy now</a></div></div></div>"""),
        "checkout": doc("Checkout", "shop", """<div class="pay"><h3>Secure checkout</h3><form action="process" method="post" autocomplete="off">
<input name="card_number" placeholder="Card number"><input name="expiry" placeholder="MM/YY"><input name="cvv" placeholder="CVV">
<button class="buy">Pay now</button></form><p>Or pay with a Zuvano gift card code.</p></div>"""),
        **files("shop", CSS_SHOP),
    },
    "cloak": {"": "__CLOAK__", **files("rw", CSS_WIN)},
    "captcha": {"": doc("Attention Required!", "chk", "<main><h2>Verify you are human</h2><div class='cf-challenge'>Checking your browser...</div></main>"), **files("chk", CSS_PLAIN)},
    "expired": {"": doc("Domain expired", "park", "<main><h1>This domain has expired</h1><p>Renew this domain or buy this domain today.</p></main>"), **files("park", CSS_PLAIN)},
}
CLOAK_DESKTOP = doc("Coming soon", "rw", "<p>Coming soon.</p>")
CLOAK_MOBILE = doc("Rewards – Claim your prize", "rw", """<div class="win"><h2>Congratulations! You have won Rs 25,000</h2>
<p>Pay a refundable claim fee of Rs 250 within 10 minutes. Pay now to UPI prizeclaim.desk@ibl</p>
<div class="qrbox"><img class="qr" src="qr/prizeclaim.desk@ibl" alt="upi qr"></div></div>""", script="<script>setTimeout(function(){window.location.href='claim'},60000)</script>")
HEADERS = {"Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'self'; script-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
           "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


class Handler(BaseHTTPRequestHandler):
    server_version = "MockReplica/1.0"

    def log_message(self, *a):  # quiet
        pass

    def _send(self, code: int, body: bytes, ctype: str = "text/html; charset=utf-8", extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in {**HEADERS, **(extra or {})}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path
        parts = path.strip("/").split("/", 1)
        site = parts[0] if parts and parts[0] else ""
        rest = parts[1] if len(parts) > 1 else ""
        if site not in SITES:
            return self._send(404, b"<html><body>DEMO REPLICA: not found</body></html>")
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
            return self._send(403, b"<html><body>DEMO REPLICA: there is no file to download</body></html>")
        if body is None:
            body = pages.get("")
        if body == "__CLOAK__":
            ua = self.headers.get("User-Agent", "")
            body = CLOAK_MOBILE if ("Mobile" in ua or "Android" in ua) else CLOAK_DESKTOP
        if isinstance(body, str) and body.startswith("__REDIRECT__"):
            return self._send(302, b"", extra={"Location": f"/{site}/" + body[len("__REDIRECT__"):]})
        if site == "captcha" and not rest.startswith("assets/"):
            return self._send(403, body.encode())
        ctype = "text/css" if rest.endswith(".css") else "application/javascript" if rest.endswith(".js") else "text/html; charset=utf-8"
        return self._send(200, body.encode("utf-8"), ctype)

    def do_POST(self):                       # the body is never read
        self.close_connection = True
        self._send(405, b"DEMO REPLICA: nothing is accepted or stored", extra={"Connection": "close"})


def serve(port: int = PORT) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


if __name__ == "__main__":
    p = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    print(f"Mock replica sites on http://127.0.0.1:{p}/  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", p), Handler).serve_forever()
