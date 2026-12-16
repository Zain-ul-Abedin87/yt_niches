"""OAuth tokens for owned channels, one file per channel, OUTSIDE the SQLite database.

Location: data/oauth/<channel_id>.json (YTI_OWN_ANALYTICS_TOKEN_DIR). data/ is git-ignored, and the
database backups (database/backups) and user-data exports (database/exports) never include it.

Protection (honest trade-off):
- Windows: the token JSON is encrypted with DPAPI (CryptProtectData, current-user scope) through
  ctypes. Only your Windows account on this PC can decrypt it; copying the file elsewhere is useless.
  It does NOT protect against malware running as your own Windows user.
- If DPAPI fails, nothing is written: save() raises TokenProtectionError and the caller revokes the
  new grant. On Windows a token is never written in plain text (audit 16 Dec 2026, finding 2).
- Linux/macOS (tests and development only): the JSON is stored in plain text with owner-only
  permissions (0600 file, 0700 folder). Anyone with your user account, or admin/root, can read it.
Developer Policies III.E.4.a lets an API client keep authorization tokens as long as needed for the
purpose you consented to; `own-analytics revoke` deletes them.
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from typing import Callable

from ...config import REPO_ROOT

_ENTROPY = b"yt-intelligence-own-analytics"


def token_dir(settings) -> Path:
    p = Path(settings.own_analytics_token_dir)
    return p if p.is_absolute() else REPO_ROOT / p


def client_secrets_path(settings) -> Path:
    p = Path(settings.own_analytics_client_secrets)
    return p if p.is_absolute() else REPO_ROOT / p


# ---- DPAPI (Windows) -------------------------------------------------------------------------
def _dpapi(protect: bool, data: bytes) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def blob(b: bytes) -> BLOB:
        buf = ctypes.create_string_buffer(b, len(b))
        return BLOB(len(b), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    src, ent, out = blob(data), blob(_ENTROPY), BLOB()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x01, ctypes.byref(out))  # UI_FORBIDDEN
    if not ok:
        raise OSError(f"DPAPI {'protect' if protect else 'unprotect'} failed (error {ctypes.GetLastError()})")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


class TokenProtectionError(OSError):
    """Raised instead of writing an OAuth token without the protection this platform requires."""


def dpapi_available() -> bool:
    return sys.platform == "win32"


class TokenStore:
    """protect/unprotect are injectable for tests; default is DPAPI on Windows, none elsewhere."""

    def __init__(self, directory: Path, *, protect: Callable[[bytes], bytes] | None = None,
                 unprotect: Callable[[bytes], bytes] | None = None, use_dpapi: bool | None = None):
        self.dir = Path(directory)
        if protect is not None and unprotect is not None:
            self._protect, self._unprotect, self.method = protect, unprotect, "dpapi"
        elif use_dpapi if use_dpapi is not None else dpapi_available():
            self._protect = lambda b: _dpapi(True, b)
            self._unprotect = lambda b: _dpapi(False, b)
            self.method = "dpapi"
        else:
            self._protect = self._unprotect = None
            self.method = "file-permissions"

    @classmethod
    def from_settings(cls, settings) -> "TokenStore":
        return cls(token_dir(settings))

    def path(self, channel_id: str) -> Path:
        if not channel_id.startswith("UC") or not channel_id.replace("-", "").replace("_", "").isalnum():
            raise ValueError(f"not a channel ID: {channel_id!r}")
        return self.dir / f"{channel_id}.json"

    def _ensure_dir(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(self.dir, 0o700)

    def save(self, channel_id: str, token: dict) -> str:
        """Write atomically; returns the protection used ('dpapi' or 'file-permissions')."""
        raw = json.dumps(token).encode("utf-8")
        method = self.method
        if self._protect is not None:
            try:
                body = {"version": 1, "channel_id": channel_id, "protection": "dpapi",
                        "data": base64.b64encode(self._protect(raw)).decode("ascii")}
            except Exception as exc:  # fail closed: never fall back to plain text
                raise TokenProtectionError(f"Encrypting the token failed ({exc}); nothing was written.") from exc
        elif sys.platform == "win32":
            raise TokenProtectionError("On Windows tokens are only stored DPAPI-encrypted; plain text is refused. "
                                       "Nothing was written.")
        else:
            body = {"version": 1, "channel_id": channel_id, "protection": "none", "token": token}
        self._ensure_dir()
        target = self.path(channel_id)
        tmp = target.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f)
        if os.name != "nt":
            os.chmod(tmp, 0o600)
        os.replace(tmp, target)
        return method

    def load(self, channel_id: str) -> dict | None:
        p = self.path(channel_id)
        if not p.exists():
            return None
        body = json.loads(p.read_text(encoding="utf-8"))
        if body.get("channel_id") != channel_id:
            raise ValueError(f"{p.name} belongs to another channel; not used")
        if body.get("protection") == "dpapi":
            if self._unprotect is None:
                raise OSError(f"{p.name} is DPAPI-encrypted and can only be read on the Windows account that wrote it")
            return json.loads(self._unprotect(base64.b64decode(body["data"])).decode("utf-8"))
        return body["token"]

    def delete(self, channel_id: str) -> bool:
        p = self.path(channel_id)
        if p.exists():
            p.unlink()
            return True
        return False

    def exists(self, channel_id: str) -> bool:
        return self.path(channel_id).exists()
