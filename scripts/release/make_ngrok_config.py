"""Write the tester ngrok endpoint config to data/release/ngrok_testers.yml (git-ignored; holds tester passwords).

One public endpoint on the account's dev domain -> the local tester router (127.0.0.1:8100), never port 8000.
ngrok's basic-auth checks each tester's name/password pair at the edge before traffic reaches this PC; the router then
sends the request to that tester's own copy, which checks the password again. Docs, the JSON API and admin paths get
404 at the edge. Prints no password.

    python scripts/release/make_ngrok_config.py --testers tester1,tester2,tester3 [--domain name.ngrok-free.dev]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "release" / "ngrok_testers.yml"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--testers", required=True)
    ap.add_argument("--domain", default="")
    ap.add_argument("--router-port", type=int, default=8100)
    a = ap.parse_args()
    if a.router_port == 8000:
        raise SystemExit("Refusing: port 8000 is the owner's dashboard.")
    creds = []
    for n in [x.strip() for x in a.testers.split(",") if x.strip()]:
        cfg = json.loads((ROOT / "data" / "testers" / f"{n}.json").read_text(encoding="utf-8"))
        pw = cfg["password"]
        if ":" in pw or "'" in pw or len(pw) < 12:
            raise SystemExit(f"{n}: password not usable for basic-auth (rotate it with tester-create).")
        creds.append(f"{cfg['name']}:{pw}")
    url = f"https://{a.domain}" if a.domain else "https://"
    yml = [
        "version: 3",
        "endpoints:",
        "  - name: testers",
    ] + ([f"    url: {url}"] if a.domain else []) + [
        "    upstream:",
        f"      url: http://127.0.0.1:{a.router_port}",
        "    traffic_policy:",
        "      on_http_request:",
        "        - expressions:",
        "            - \"req.url.path.startsWith('/docs') || req.url.path.startsWith('/redoc') || "
        "req.url.path.startsWith('/openapi') || req.url.path.startsWith('/api')\"",
        "          actions:",
        "            - type: custom-response",
        "              config:",
        "                status_code: 404",
        "                body: Not found",
        "        - actions:",
        "            - type: basic-auth",
        "              config:",
        "                realm: YT Intelligence test copy",
        "                credentials:",
    ] + [f"                  - '{c}'" for c in creds]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(yml) + "\n", encoding="utf-8")
    print(f"Wrote {OUT} for {len(creds)} testers -> 127.0.0.1:{a.router_port} ({url})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
