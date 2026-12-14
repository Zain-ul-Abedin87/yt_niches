import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import benchmark_llm as b  # noqa: E402

GOOD = json.dumps({"ideas": [
    {"title": "Which Water Filters Remove Viruses, Not Just Bacteria?", "evidence_ids": ["E3", "E5"],
     "reason": "37 similar viewer questions, yet only 2 recent videos cover virus-rated purification."},
    {"title": "Why Bug-Out Bags Fail in the First 24 Hours: A Checklist", "evidence_ids": ["E1", "E4"],
     "reason": "E1 has an outlier_ratio of 6.1 at 9 days old, and the keyword has 12 recent competing videos."},
    {"title": "Swamp Water Filter Comparison, Revisited", "evidence_ids": ["E2"],
     "reason": "E2 reached 188,000 views in 21 days with an outlier_ratio of 3.4."},
]})

# Real outputs from benchmark 1 (2026-12-14), kept as regression cases.
BENCH1_TRIAL1 = json.dumps({"ideas": [
    {"evidence_ids": ["E1", "E4"], "title": "The 7 Essential Items Every Bug-Out Bag Should Actually Have",
     "reason": "A video titled 'Why Most Bug-Out Bags Fail in the First 24 Hours' has high outlier ratio and views, "
               "indicating strong audience interest in bug-out bag flaws, while a gap exists in checklists."},
    {"evidence_ids": ["E2", "E3", "E5"], "title": "How to Purify Water to Remove Viruses (Not Just Bacteria)",
     "reason": "A viewer question about virus removal in filters and a demand signal show a gap in content."},
    {"evidence_ids": ["E6"], "title": "3 Critical Mistakes in Winter Car Survival Kits You Must Avoid",
     "reason": "A video on winter car survival kit mistakes has a moderate view count and outlier ratio."},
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
    req = next(c[2] for c in calls if c[1] == "/api/chat")
    assert all(m in ("GET", "POST") and p in ("/api/tags", "/api/show", "/api/chat", "/api/ps") for m, p, _ in calls)
    assert req["think"] is False and req["options"]["num_ctx"] == 8192
    assert req["options"]["num_predict"] == 1024  # Qwen README: unlimited generation can run away


def test_partial_gpu_is_flagged():
    res = {"grounded_runs": 3, "quality_passed_runs": 3, "trials": 3, "median_tokens_per_s": 12, "memory_fit": {"gpu_percent": 82}}
    assert b.verdict(res, 10).startswith("USABLE WITH CAUTION")


def test_quality_checks():
    assert b.quality_checks(GOOD)["passed"], b.quality_checks(GOOD)["problems"]
    bad = json.loads(GOOD)
    bad["ideas"][1]["title"] = bad["ideas"][0]["title"]
    bad["ideas"][2]["title"] = "SHOCKING filter test"
    q = b.quality_checks(json.dumps(bad))
    assert not q["distinct_titles"] and not q["no_banned_phrases"] and not q["passed"]


def test_no_whitelisted_three():
    # "3" was whitelisted before; it must now count as invented unless the cited evidence has it.
    bad = json.loads(GOOD)
    bad["ideas"][2]["title"] = "3 Swamp Water Filter Mistakes"
    assert "3" in b.score_output(json.dumps(bad))["invented_numbers"]


def test_numbers_must_come_from_cited_evidence():
    bad = json.loads(GOOD)
    bad["ideas"][2]["reason"] = "Only 37 similar questions were asked."  # 37 is in E3, but this idea cites E2 only
    s = b.score_output(json.dumps(bad))
    assert "37" in s["invented_numbers"] and not s["grounded"]


def test_k_suffix_and_number_words():
    ok = json.loads(GOOD)
    ok["ideas"][2]["reason"] = "E2 reached 188K views in 21 days."
    assert b.score_output(json.dumps(ok))["grounded"]
    bad = json.loads(GOOD)
    bad["ideas"][2]["title"] = "Seven Swamp Water Filter Results"
    assert b.score_output(json.dumps(bad))["number_words"] == ["seven"]


def test_fabricated_quote_and_metric_attribution():
    bad = json.loads(GOOD)
    bad["ideas"][2]["reason"] = "A video titled 'Filters That Kill Every Virus' got 188,000 views."
    bad["ideas"][1]["reason"] = "E1 has an outlier_ratio of 6.1 and a clear content gap."  # E1/E4 have no gap item
    s = b.score_output(json.dumps(bad))
    assert s["fabricated_quotes"] == ["Filters That Kill Every Virus"]
    assert s["unsupported_metric_claims"] == ["gap"] and not s["grounded"]


def test_real_quote_is_allowed():
    ok = json.loads(GOOD)
    ok["ideas"][1]["reason"] = "E1, 'Why Most Bug-Out Bags Fail in the First 24 Hours', is 9 days old."
    assert b.score_output(json.dumps(ok))["fabricated_quotes"] == []


def test_benchmark1_trial1_fails_every_way_it_should():
    s = b.score_output(BENCH1_TRIAL1)
    q = b.quality_checks(BENCH1_TRIAL1)
    assert set(s["invented_numbers"]) == {"7", "3"} and "gap" in s["unsupported_metric_claims"] and not s["grounded"]
    assert not q["no_absolutes"] and not q["no_banned_phrases"] and not q["specific_reasons"] and not q["passed"]


def test_unsupported_promise_and_evidence_exemption():
    bad = json.loads(GOOD)
    bad["ideas"][1]["title"] = "Bug-Out Bag Checklist: Proven Results"  # E1/E4 contain no 'proven'/'result'
    assert not b.quality_checks(json.dumps(bad))["no_unsupported_promises"]
    ok = json.loads(GOOD)
    ok["ideas"][0]["title"] = "Which Filter Actually Removes Viruses, Not Just Bacteria?"  # E3's own wording
    assert b.quality_checks(json.dumps(ok))["no_banned_phrases"]


def test_overstated_weak_evidence():
    bad = json.loads(GOOD)
    bad["ideas"][2] = {"title": "Winter Car Survival Kit Mistakes Explained", "evidence_ids": ["E6"],
                       "reason": "E6 shows strong interest with 96,000 views."}  # E6 outlier_ratio is 1.1
    q = b.quality_checks(json.dumps(bad))
    assert not q["no_overstatement"] and q["specific_reasons"]


def test_parse_tasklist_csv():
    out = ('"ollama app.exe","4100","Console","1","45,120 K"\n'
           '"ollama.exe","4200","Console","1","1.048.576 K"\n'
           '"chrome.exe","1","Console","1","999,999 K"\n')
    assert b.parse_tasklist_csv(out) == {"ollama app.exe": 44, "ollama.exe": 1024}


def test_sampler_records_peaks():
    vals = iter([{"used_mib": 800, "util_pct": 0}, {"used_mib": 4600, "util_pct": 95}] + [None] * 100)
    s = b.ResourceSampler(interval=0.01, gpu=lambda: next(vals), ram=lambda: {"ollama.exe": 300})
    s.start()
    import time as _t
    _t.sleep(0.1)
    m = s.stop()
    assert m["peak_vram_used_mib"] == 4600 and m["peak_gpu_util_pct"] == 95 and m["peak_ollama_ram_mib"] == 300


def test_gpu_memory_absent_is_none(monkeypatch):
    monkeypatch.setattr(b.shutil, "which", lambda _: None)
    assert b.gpu_memory() is None


def test_default_candidate_is_4b_only():
    from backend.app.config import Settings
    assert Settings(_env_file=None).llm_candidate_models == "qwen3:4b-instruct-2507-q4_K_M"


def _mock(content: str, thinking: str = ""):
    def handler(req: httpx.Request):
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "digest": "abc123", "size": 2_500_000_000}]})
        if req.url.path == "/api/show":
            return httpx.Response(200, json={
                "details": {"family": "qwen3", "parameter_size": "4.0B", "quantization_level": "Q4_K_M", "format": "gguf"},
                "model_info": {"general.architecture": "qwen3", "qwen3.block_count": 36,
                               "qwen3.attention.head_count_kv": 8, "qwen3.context_length": 262144},
                "capabilities": ["completion"], "template": "{{ .Prompt }}"})
        if req.url.path == "/api/chat":
            body = json.loads(req.content)
            if body.get("keep_alive") == 0:
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"message": {"content": content, "thinking": thinking},
                                             "eval_count": 300, "eval_duration": 10_000_000_000,
                                             "prompt_eval_count": 900, "prompt_eval_duration": 1_000_000_000})
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "qwen3:4b", "size": 4_000_000_000,
                                                         "size_vram": 3_000_000_000, "context_length": 8192}]})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_identity_ram_split_and_prompt_speed(monkeypatch):
    monkeypatch.setattr(b.time, "sleep", lambda _: None)
    monkeypatch.setattr(b, "gpu_memory", lambda: None)
    res = b.benchmark_model(_mock(GOOD), "http://x", "qwen3:4b", trials=1, num_ctx=8192)
    ident = res["identity"]
    assert ident["digest"] == "abc123" and ident["quantization_level"] == "Q4_K_M"
    assert ident["model_info"]["block_count"] == 36 and ident["model_info"]["attention.head_count_kv"] == 8
    assert res["memory_fit"]["size_system_ram_gb"] == 1.0 and res["memory_fit"]["gpu_percent"] == 75
    assert res["runs"][0]["prompt_tokens_per_s"] == 900.0 and res["thinking_leak_runs"] == 0


def test_thinking_despite_think_false_is_rejected(monkeypatch):
    monkeypatch.setattr(b.time, "sleep", lambda _: None)
    monkeypatch.setattr(b, "gpu_memory", lambda: None)
    res = b.benchmark_model(_mock(GOOD, thinking="Let me reason..."), "http://x", "qwen3:4b", trials=1, num_ctx=8192)
    assert res["thinking_leak_runs"] == 1
    assert b.verdict(res, 10).startswith("REJECT: reasoned")


def test_identity_failure_is_not_fatal():
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(500)))
    assert "error" in b.model_identity(http, "http://x", "qwen3:4b")
