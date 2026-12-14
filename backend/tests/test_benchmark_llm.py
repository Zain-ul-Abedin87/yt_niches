import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import benchmark_llm as b  # noqa: E402

GOOD = json.dumps({"ideas": [
    {"title": "Which Water Filters Actually Stop Viruses?", "evidence_ids": ["E3", "E5"], "reason": "37 similar questions, only 2 recent videos."},
    {"title": "Bug-Out Bag Checklist Mistakes", "evidence_ids": ["E1", "E4"], "reason": "E1 ran 6.1x its channel median."},
    {"title": "Swamp Water Filter Test Part 2", "evidence_ids": ["E2"], "reason": "Strong outlier."},
]})


def test_grounded_output_passes():
    assert b.score_output(GOOD)["grounded"]


def test_invented_number_and_fake_id_fail():
    bad = json.loads(GOOD)
    bad["ideas"][0]["reason"] = "Searched 90,000 times a month."
    bad["ideas"][1]["evidence_ids"] = ["E9"]
    s = b.score_output(json.dumps(bad))
    assert not s["grounded"] and "90000" in s["invented_numbers"] and s["unknown_evidence_ids"] == ["E9"]


def test_invalid_json_fails():
    assert not b.score_output("Sure! Here are ideas:")["json_valid"]


def test_benchmark_flow_never_pulls_and_unloads(monkeypatch):
    calls = []

    def handler(req: httpx.Request):
        calls.append((req.method, req.url.path, json.loads(req.content) if req.content else None))
        if req.url.path == "/api/chat":
            body = json.loads(req.content)
            if body.get("keep_alive") == 0:
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"message": {"content": GOOD}, "eval_count": 300,
                                             "eval_duration": 10_000_000_000, "load_duration": 2_000_000_000})
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 4_000_000_000,
                                                         "size_vram": 4_000_000_000, "details": {"quantization_level": "Q4_K_M"}}]})
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(b.time, "sleep", lambda _: None)
    monkeypatch.setattr(b, "gpu_memory", lambda: None)
    res = b.benchmark_model(http, "http://x", "qwen3:4b", trials=2, num_ctx=8192)
    assert res["grounded_runs"] == 2 and res["median_tokens_per_s"] == 30.0
    assert res["memory_fit"]["gpu_percent"] == 100
    assert b.verdict(res, 10).startswith("PASS")
    assert not any("/api/pull" in path for _, path, _ in calls)
    assert calls[-1][2]["keep_alive"] == 0  # model unloaded at the end
    req = calls[0][2]
    assert req["think"] is False and req["options"]["num_ctx"] == 8192


def test_partial_gpu_is_flagged():
    res = {"grounded_runs": 3, "quality_passed_runs": 3, "trials": 3, "median_tokens_per_s": 12, "memory_fit": {"gpu_percent": 82}}
    assert b.verdict(res, 10).startswith("USABLE WITH CAUTION")


def test_quality_checks():
    assert b.quality_checks(GOOD)["passed"]
    bad = json.loads(GOOD)
    bad["ideas"][1]["title"] = bad["ideas"][0]["title"]
    bad["ideas"][2]["title"] = "SHOCKING filter test"
    q = b.quality_checks(json.dumps(bad))
    assert not q["distinct_titles"] and not q["no_banned_phrases"] and not q["passed"]


def test_gpu_memory_absent_is_none(monkeypatch):
    monkeypatch.setattr(b.shutil, "which", lambda _: None)
    assert b.gpu_memory() is None


def test_default_candidate_is_4b_only():
    from backend.app.config import Settings
    assert Settings(_env_file=None).llm_candidate_models == "qwen3:4b"
