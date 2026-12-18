"""Make every tester copy accept the current ngrok address (the free plan can't reserve one, so it can change
after an ngrok restart). Prints CHANGED when a copy must be restarted to pick it up, else SAME.

    python scripts/release/sync_hosts.py <host> --testers tester1,tester2,tester3
"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("host")
ap.add_argument("--testers", default="tester1,tester2,tester3")
a = ap.parse_args()
host = a.host.replace("https://", "").replace("http://", "").strip("/").lower()
if not host.endswith((".ngrok-free.app", ".ngrok-free.dev", ".ngrok.app", ".ngrok.dev")):
    raise SystemExit(f"Refusing: {host} is not an ngrok address.")
changed = False
for n in [x.strip() for x in a.testers.split(",") if x.strip()]:
    p = ROOT / "data" / "testers" / f"{n}.json"
    cfg = json.loads(p.read_text(encoding="utf-8"))
    want = f"{n}.localhost,{host}"
    if cfg.get("hosts") != want:
        cfg["hosts"] = want
        p.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
        changed = True
print("CHANGED" if changed else "SAME")
