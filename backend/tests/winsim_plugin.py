"""pytest plugin: run tests as if on Windows, for the OAuth token store only.

Used by test_token_protection_windows.py to rerun the own-analytics suites with the token store
believing it runs on Windows, where plain-text tokens are refused. This is how the 16 Dec Windows
failures (test fixtures that wrote plain-text tokens) are kept from coming back on Linux CI.
"""
from __future__ import annotations

import sys as _sys
import types


def pytest_configure(config):
    from backend.app.services.own_analytics import token_store as T
    fake = types.SimpleNamespace(**{k: getattr(_sys, k) for k in dir(_sys) if not k.startswith("__")})
    fake.platform = "win32"
    T.sys = fake
