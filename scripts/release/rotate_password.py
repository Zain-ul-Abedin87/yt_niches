"""Give one tester a new password (their saved work stays). Prints no password.

    python scripts/release/rotate_password.py tester2
Then: python scripts/release/make_ngrok_config.py --testers tester1,tester2,tester3
      and restart: scripts\\release\\stop_all.ps1, start_testers.ps1, start_ngrok.ps1
Read the new password only on this PC:  (Get-Content data\\testers\\tester2.json | ConvertFrom-Json).password
"""
import json
import secrets
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
name = sys.argv[1] if len(sys.argv) > 1 else ""
p = ROOT / "data" / "testers" / f"{name}.json"
if not name or not p.exists():
    raise SystemExit("Usage: rotate_password.py <tester name> (an existing tester)")
alphabet = string.ascii_letters + string.digits + "-_"
cfg = json.loads(p.read_text(encoding="utf-8"))
cfg["password"] = "".join(secrets.choice(alphabet) for _ in range(22))
p.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
print(f"New password stored for {name} in data/testers/{name}.json. Rebuild the ngrok config and restart (see above).")
