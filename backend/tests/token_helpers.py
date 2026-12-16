"""OAuth token protection in tests.

Production stores own-analytics tokens only DPAPI-encrypted on Windows and refuses plain text there
(fail closed). Tests must not depend on the real Windows DPAPI of whoever runs them, and must not write
plain-text tokens either, because Windows refuses that. So conftest gives every test the same stand-in:
a reversible, clearly fake "protection" that runs through the real save/load code on every platform.
The real DPAPI is exercised on Windows only, in test_token_protection_windows.py.
"""
from __future__ import annotations

from backend.app.services.own_analytics import token_store as T

REAL_DPAPI = T._dpapi  # captured at import, before any test patches it
_MARK = b"FAKE-DPAPI:"


def fake_protect(data: bytes) -> bytes:
    return _MARK + bytes(x ^ 0x5A for x in data)


def fake_unprotect(data: bytes) -> bytes:
    if not data.startswith(_MARK):
        raise OSError("not written by the test stand-in")
    return bytes(x ^ 0x5A for x in data[len(_MARK):])


def fake_dpapi(protect: bool, data: bytes) -> bytes:
    return fake_protect(data) if protect else fake_unprotect(data)


def protected_test_store(directory):
    """A TokenStore for tests: protected (never plain text), the same on Windows and elsewhere."""
    return T.TokenStore(directory, protect=fake_protect, unprotect=fake_unprotect)
