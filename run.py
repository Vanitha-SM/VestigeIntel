"""Start Vestige Intel:  python run.py   then open http://127.0.0.1:8000"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import uvicorn  # noqa: E402

from vestige import auth, config, db, monitor  # noqa: E402


def main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    s = config.settings()
    db.conn()
    created = auth.ensure_initial_users()
    if created:
        print(f"\nFirst run: accounts created (also saved to {config.data_dir() / 'initial_credentials.txt'}):")
        for u, r, p in created:
            print(f"  {u:10} role={r:20} password={p}")
        print()
    if (s.get("demo_hosts") or {}).get("enabled"):
        from mock_sites import server as replicas
        from mock_sites.server import serve
        replicas.changed = bool(db.kv_get("demo_change"))
        port = int(s["demo_hosts"]["base_url"].rsplit(":", 1)[-1].split("/")[0])
        try:
            serve(port)
            print(f"Offline demo replica sites running on {s['demo_hosts']['base_url']}")
        except OSError:
            print(f"Replica site port {port} already in use; assuming replicas are running there.")
    monitor.start_scheduler()
    print(f"Vestige Intel on http://{s['app']['host']}:{s['app']['port']}")
    uvicorn.run("vestige.api:app", host=s["app"]["host"], port=int(s["app"]["port"]), log_level="warning")


if __name__ == "__main__":
    main()
