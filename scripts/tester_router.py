"""Tester router: one local entry point for several isolated tester copies behind ONE ngrok endpoint.

The free ngrok plan gives one dev domain, so every tester reaches the same https address. This router reads the
HTTP Basic user name (the tester's name) and forwards the request, unchanged, to that tester's own copy on
127.0.0.1:<port>. It never decides who is allowed in: the tester's copy checks the password itself (and ngrok's
basic-auth checks the name/password pair at the edge before anything reaches this PC). A name it doesn't know gets
401. The owner's dashboard (port 8000) is never a target.

    python scripts/tester_router.py --testers tester1,tester2,tester3      # listens on 127.0.0.1:8100

Logs: method, path (no query), status and tester name only. Never the Authorization header or the password.
"""
from __future__ import annotations

import argparse
import base64
import binascii
import json
import logging
import sys
from pathlib import Path

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, StreamingResponse
from starlette.routing import Route

ROOT = Path(__file__).resolve().parents[1]
TESTERS = ROOT / "data" / "testers"
OWNER_PORT = 8000
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length"}
BLOCKED = ("/docs", "/redoc", "/openapi.json", "/api")
REALM = 'Basic realm="YT Intelligence test copy", charset="UTF-8"'
log = logging.getLogger("tester_router")


def load_routes(names: list[str]) -> dict[str, int]:
    routes = {}
    for n in names:
        cfg = json.loads((TESTERS / f"{n}.json").read_text(encoding="utf-8"))
        port = int(cfg["port"])
        if port == OWNER_PORT:
            raise SystemExit(f"Refusing: {n} points at the owner's port {OWNER_PORT}.")
        routes[cfg["name"].lower()] = port
    return routes


def user_of(header: str | None) -> str | None:
    if not header or not header.lower().startswith("basic "):
        return None
    try:
        raw = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    return raw.partition(":")[0].strip().lower() or None


def make_app(routes: dict[str, int]) -> Starlette:
    client = httpx.AsyncClient(timeout=httpx.Timeout(60.0), follow_redirects=False)

    def challenge(text: str) -> PlainTextResponse:
        return PlainTextResponse(text, status_code=401, headers={"WWW-Authenticate": REALM, "Cache-Control": "no-store"})

    async def proxy(request: Request):
        path = request.url.path
        if any(path == b or path.startswith(b + "/") for b in BLOCKED):
            return PlainTextResponse("Not found", status_code=404)
        name = user_of(request.headers.get("authorization"))
        if name is None:
            log.info("%s %s 401 -", request.method, path)
            return challenge("Sign in with your tester name and password.")
        port = routes.get(name)
        if port is None:
            log.info("%s %s 401 unknown-name", request.method, path)
            return challenge("Unknown tester name. Use the name and password you were sent.")
        headers = [(k, v) for k, v in request.headers.raw if k.decode("latin-1").lower() not in HOP]
        if not any(k.lower() == b"x-forwarded-for" for k, _ in headers):
            # reached locally, not through ngrok: still a tester request, never the copy's owner view
            headers.append((b"x-forwarded-for", b"127.0.0.1"))
        url = f"http://127.0.0.1:{port}{path}" + (f"?{request.url.query}" if request.url.query else "")
        try:
            upstream = await client.send(
                client.build_request(request.method, url, headers=headers, content=await request.body()), stream=True)
        except httpx.HTTPError:
            log.warning("%s %s 502 %s (copy not running)", request.method, path, name)
            return PlainTextResponse("This test copy is not running right now. Please try again later.", status_code=502)
        log.info("%s %s %s %s", request.method, path, upstream.status_code, name)
        out = [(k, v) for k, v in upstream.headers.raw if k.decode("latin-1").lower() not in HOP]

        async def body():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()
        resp = StreamingResponse(body(), status_code=upstream.status_code)
        resp.raw_headers = [h for h in resp.raw_headers if h[0].lower() != b"content-type"] + out
        return resp

    methods = ["GET", "POST", "HEAD", "PUT", "PATCH", "DELETE", "OPTIONS"]
    return Starlette(routes=[Route("/{path:path}", proxy, methods=methods)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--testers", required=True, help="comma-separated tester names, e.g. tester1,tester2,tester3")
    ap.add_argument("--port", type=int, default=8100)
    a = ap.parse_args()
    if a.port == OWNER_PORT:
        print("Refusing to listen on the owner's port.")
        return 2
    routes = load_routes([n.strip() for n in a.testers.split(",") if n.strip()])
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    print(f"Tester router on http://127.0.0.1:{a.port}/ -> " + ", ".join(f"{n}:{p}" for n, p in routes.items()))
    uvicorn.run(make_app(routes), host="127.0.0.1", port=a.port, access_log=False, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
