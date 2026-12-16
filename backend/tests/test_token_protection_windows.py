"""Regression tests for the 16 Dec 2026 Windows failures in the own-analytics suites.

Cause: test fixtures built TokenStore(..., use_dpapi=False) and saved tokens as plain text. On Windows
the store correctly refuses plain text (fail closed), so 21 own-analytics tests failed there and passed
on Linux. Fixtures now use a fake protection on every platform; production code is unchanged.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from backend.app.services.own_analytics import token_store as T
from backend.tests import token_helpers as H

REPO = Path(__file__).resolve().parents[2]
SPZ = "UC3mTsRpmU2NX3nlN2x1ojSA"


def test_test_store_works_where_plaintext_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(T.sys, "platform", "win32")
    with pytest.raises(T.TokenProtectionError):  # production rule still holds
        T.TokenStore(tmp_path / "plain", use_dpapi=False).save(SPZ, {"refresh_token": "RT"})
    st = H.protected_test_store(tmp_path / "ok")
    assert st.save(SPZ, {"refresh_token": "RT-SECRET"}) == "dpapi"
    raw = (tmp_path / "ok" / f"{SPZ}.json").read_text()
    assert "RT-SECRET" not in raw and json.loads(raw)["protection"] == "dpapi"
    assert st.load(SPZ) == {"refresh_token": "RT-SECRET"}


def test_default_store_in_tests_is_protected_not_plaintext(tmp_path):
    st = T.TokenStore(tmp_path)  # what the CLI and service build via from_settings
    assert st.method == "dpapi"
    st.save(SPZ, {"refresh_token": "RT-SECRET"})
    assert "RT-SECRET" not in (tmp_path / f"{SPZ}.json").read_text()


def test_no_test_saves_a_plaintext_token():
    offenders = []
    for p in (REPO / "backend" / "tests").glob("test_*.py"):
        if p.name == Path(__file__).name:  # the deliberate refusal check above
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if "use_dpapi=False" in line and ".save(" in line:
                offenders.append(f"{p.name}:{n}")
    assert not offenders, offenders


def test_own_analytics_suites_pass_as_if_on_windows():
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "backend.tests.winsim_plugin",
                        "backend/tests/test_own_analytics.py", "backend/tests/test_own_analytics_reach.py"],
                       cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert " passed" in r.stdout and "failed" not in r.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="real DPAPI exists only on Windows")
def test_real_dpapi_round_trip_on_windows(tmp_path):
    # Dummy values only; no real Google token is read or written.
    st = T.TokenStore(tmp_path, protect=lambda b: H.REAL_DPAPI(True, b),
                      unprotect=lambda b: H.REAL_DPAPI(False, b))
    st.save(SPZ, {"refresh_token": "DUMMY-RT-123"})
    raw = (tmp_path / f"{SPZ}.json").read_text()
    assert "DUMMY-RT-123" not in raw and json.loads(raw)["protection"] == "dpapi"
    assert st.load(SPZ) == {"refresh_token": "DUMMY-RT-123"}
