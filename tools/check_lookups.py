"""Try the live domain lookups on named domains without touching the app's data or settings.

    python -m tools.check_lookups wikipedia.org python.org

Sends each domain name to rdap.org and its registry, the computer's DNS server and Team Cymru, and opens one TLS connection to the site itself.
Use it only for domains you may contact. Results go to a temporary database.
"""
from __future__ import annotations

import argparse
import copy
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

FIELDS = ("registrar", "created", "expires", "status", "abuse_email", "nameservers", "mx", "ip", "asn", "hosting_org", "tls_issuer", "tls_valid_to", "tls_fingerprint")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("domains", nargs="+")
    args = ap.parse_args()
    from vestige import config, db, domain_intel
    live = copy.deepcopy(config.settings())
    live["network"]["allow_live_lookups"] = True             # for this process only; settings.yaml is not changed
    config.settings = lambda: live
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        os.environ["VESTIGE_DB"], os.environ["VESTIGE_DATA_DIR"] = f"{tmp}/lookups.db", tmp
        db.conn()

        def one(domain: str) -> tuple[dict, float]:
            t0 = time.perf_counter()
            return domain_intel.lookup(domain, force=True), time.perf_counter() - t0
        with ThreadPoolExecutor(4) as pool:
            for domain, (data, spent) in zip(args.domains, pool.map(one, args.domains)):
                s = data["summary"]
                missing = [f for f in FIELDS if not s.get(f)]
                print(f"\n{domain}  ({spent:.1f}s)  {len(FIELDS) - len(missing)} of {len(FIELDS)} fields")
                for part in ("rdap", "dns", "asn", "tls"):
                    d = data.get(part) or {}
                    if error := d.get("error") or d.get("errors"):
                        print(f"  {part} FAILED: {error}")
                print(f"  registrar {s['registrar']} | created {s['created']} | expires {s['expires']} | abuse {s['abuse_email']}")
                print(f"  ip {s['ip']} | {s['asn']} {s['hosting_org']} | ns {len(s['nameservers'])} | mx {len(s['mx'])} | cert {s['tls_issuer']} until {s['tls_valid_to']}")
                print(f"  flags: expired {s['tls_expired']}, self-signed {s['tls_self_signed']}, name mismatch {s['tls_hostname_mismatch']}, missing {s['tls_missing']}")
                if note := (data.get("tls") or {}).get("bare_domain_error"):
                    print(f"  certificate read from {data['tls']['host']}; the bare domain failed: {note[-60:]}")
                if missing:
                    print(f"  not available: {', '.join(missing)}")


if __name__ == "__main__":
    main()
