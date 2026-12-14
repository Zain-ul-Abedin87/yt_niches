import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import benchmark_llm as b  # noqa: E402

# v3 output: the model writes titles, angles and citations only, with no numbers.
GOOD = json.dumps({"ideas": [
    {"title": "Which Water Filters Stop Viruses, Not Just Bacteria?", "evidence_ids": ["E3", "E5"],
     "angle": "Viewers ask which filters handle viruses, and the gap item shows little recent coverage of "
              "virus-rated purification."},
    {"title": "Why Bug-Out Bags Fall Apart Early, and What a Checklist Should Cover", "evidence_ids": ["E1", "E4"],
     "angle": "A recent bug-out bag failure video is far ahead of its channel's usual results, and checklist "
              "searches have competing videos to study."},
    {"title": "Packing a Winter Car Kit Without the Common Mistakes", "evidence_ids": ["E6"],
     "angle": "Covers the winter car kit errors from the cited video, which performs about as well as its "
              "channel usually does."},
]})

# Real outputs from benchmark 1 and benchmark 2 (2026-12-14), kept as regression cases.
BENCH1_TRIAL1 = json.dumps({"ideas": [
    {"evidence_ids": ["E1", "E4"], "title": "The 7 Essential Items Every Bug-Out Bag Should Actually Have",
     "reason": "A video titled 'Why Most Bug-Out Bags Fail in the First 24 Hours' has high outlier ratio and views, "
               "indicating strong audience interest in bug-out bag flaws, while a gap exists in checklists."},
    {"evidence_ids": ["E2", "E3", "E5"], "title": "How to Purify Water to Remove Viruses (Not Just Bacteria)",
     "reason": "A viewer question about virus removal in filters and a demand signal show a gap in content."},
    {"evidence_ids": ["E6"], "title": "3 Critical Mistakes in Winter Car Survival Kits You Must Avoid",
     "reason": "A video on winter car survival kit mistakes has a moderate view count and outlier ratio."},
]})
V2 = json.loads(Path(__file__).resolve().parents[2].joinpath(
    "docs/benchmarks/2026-12-14_qwen3-4b-instruct-2507_hp-victus_v2.json").read_text(encoding="utf-8"))
V2_RUNS = [r["response"] for r in V2["results"][0]["runs"]]


def _with(idea_index: int, **fields) -> str:
    d = json.loads(GOOD)
    d["ideas"][idea_index].update(fields)
    return json.dumps(d)


def test_grounded_output_passes():
    assert b.score_output(GOOD)["grounded"], b.score_output(GOOD)
    q = b.quality_checks(GOOD)
    assert q["passed"], q["problems"]


def test_evidence_clusters():
    c = b.EVIDENCE_CLUSTER
    assert c["E1"] == c["E4"] and c["E2"] == c["E3"] == c["E5"]
    assert len({c["E1"], c["E2"], c["E6"]}) == 3


def test_any_number_from_the_model_fails():
    # v3: even a TRUE figure from the cited evidence is rejected; code renders figures.
    s = b.score_output(_with(1, angle="E1 has an outlier_ratio of 6.1 at nine days old."))
    assert s["llm_numbers"] == ["6.1"] and s["number_words"] == ["nine"] and not s["grounded"]
    assert b.score_output(_with(2, title="Winter Car Kit Mistakes, Part 2"))["llm_numbers"] == ["2"]


def test_no_whitelisted_three():
    s = b.score_output(_with(2, title="3 Winter Car Kit Mistakes"))
    assert "3" in s["llm_numbers"] and "3" in s["invented_numbers"] and not s["grounded"]


def test_numbers_from_uncited_evidence_are_invented():
    s = b.score_output(_with(2, angle="Only 37 similar questions were asked about winter car kits."))
    assert "37" in s["invented_numbers"] and not s["grounded"]


def test_k_suffix_and_number_words():
    assert b.score_output(_with(1, angle="E1 reached 412K views on bug-out bags."))["llm_numbers"] == ["412000"]
    assert b.score_output(_with(2, title="Seven Winter Car Kit Mistakes"))["number_words"] == ["seven"]
    assert "one" in b.score_output(_with(2, angle="Only one winter car kit video covers this."))["number_words"]


def test_render_facts_is_the_only_source_of_figures():
    rendered = b.render_ideas(GOOD)
    for idea, raw in zip(rendered, json.loads(GOOD)["ideas"]):
        assert idea["title"] == raw["title"] and idea["evidence_ids"] == raw["evidence_ids"]
        allowed = set().union(*(b._evidence_numbers(b.EVIDENCE_BY_ID[i]) for i in idea["evidence_ids"]))
        for fact in idea["facts"]:
            assert b._numbers(b._ID.sub(" ", fact)) <= allowed, fact
    assert "412,000 views in 9 days; outlier_ratio 6.1" in rendered[1]["facts"][0]
    assert b.render_ideas("not json") is None


def test_fabricated_quote_and_metric_attribution():
    s = b.score_output(_with(2, angle="A video titled 'Filters That Kill Every Virus' covers winter car kits."))
    assert s["fabricated_quotes"] == ["Filters That Kill Every Virus"] and not s["grounded"]
    s = b.score_output(_with(1, angle="Bug-out bag checklists are a clear content gap with strong demand."))
    assert set(s["unsupported_metric_claims"]) == {"gap", "demand"} and not s["grounded"]


def test_real_quote_is_allowed():
    s = b.score_output(_with(1, angle="The video 'Why Most Bug-Out Bags Fail in the First 24 Hours' far "
                                      "outpaces its channel, and bag checklists have competing videos."))
    assert s["fabricated_quotes"] == []


def test_irrelevant_filler_citation_fails():
    # Benchmark 2, trials 2/4/7/10: E6 (winter car kit) cited on a water-filter idea.
    s = b.score_output(_with(0, evidence_ids=["E3", "E5", "E6"]))
    assert s["irrelevant_citations"] == ["E6:Which Water Filters Stop Viruses, Not Just Bacteria?"]
    assert not s["grounded"]


def test_duplicate_topic_detected_even_with_different_titles():
    dup = _with(2, title="Do Swamp Water Filters Handle Viruses?", evidence_ids=["E2", "E3"],
                angle="Viewers of the swamp water filter video ask about virus removal.")
    q = b.quality_checks(dup)
    assert q["distinct_titles"] and not q["distinct_topics"] and not q["passed"]


def test_distinct_topics_in_same_niche_pass():
    # Water and bug-out bags are both survival topics; generic words must not merge them.
    assert b.duplicate_topics(json.loads(GOOD)["ideas"]) == []


def test_copied_labels():
    q = b.quality_checks(_with(0, title="Virus-Rated Water Purification for Preppers"))  # E5 topic, verbatim
    assert not q["no_copied_labels"] and not q["passed"]
    q = b.quality_checks(_with(2, title="Winter Car Survival Kit Mistakes"))  # E6 title, verbatim
    assert not q["no_copied_labels"]
    q = b.quality_checks(_with(1, title="Bug Out Bag Checklist Performance"))  # keyword + filler only
    assert not q["no_copied_labels"]
    # A keyword inside a title with its own angle is normal search practice, not a copy.
    q = b.quality_checks(_with(1, title="Bug Out Bag Checklist Mistakes Before You Leave Home"))
    assert q["no_copied_labels"], q["problems"]


def test_angle_required():
    assert not b.quality_checks(_with(2, angle="Good idea."))["angles_present"]


def test_benchmark1_trial1_fails_every_way_it_should():
    s = b.score_output(BENCH1_TRIAL1)
    q = b.quality_checks(BENCH1_TRIAL1)
    assert set(s["llm_numbers"]) == {"7", "3", "24"} and set(s["invented_numbers"]) == {"7", "3"}
    assert "gap" in s["unsupported_metric_claims"] and not s["grounded"]
    assert not q["no_absolutes"] and not q["no_banned_phrases"] and not q["passed"]


def test_every_benchmark2_output_fails_v3():
    # Manual audit of benchmark 2: 0/10 publishable (duplicate virus topic in every trial, copied E5 label).
    for raw in V2_RUNS:
        q = b.quality_checks(raw)
        assert not q["distinct_topics"] and not q["no_copied_labels"] and not q["passed"]


def test_quality_checks():
    bad = json.loads(GOOD)
    bad["ideas"][1]["title"] = bad["ideas"][0]["title"]
    bad["ideas"][2]["title"] = "SHOCKING winter car kit test"
    q = b.quality_checks(json.dumps(bad))
    assert not q["distinct_titles"] and not q["no_banned_phrases"] and not q["no_unsupported_promises"]
    assert not q["passed"]


def test_unsupported_promise_and_evidence_exemption():
    assert not b.quality_checks(_with(1, title="Bug-Out Bag Checklist: Proven Results"))["no_unsupported_promises"]
    ok = _with(0, title="Which Filter Actually Removes Viruses From Your Water?")  # 'actually' is E3's own wording
    assert b.quality_checks(ok)["no_banned_phrases"]


def test_overstated_weak_evidence():
    q = b.quality_checks(_with(2, angle="The winter car kit video shows strong interest from viewers."))
    assert not q["no_overstatement"]  # E6 outlier_ratio is 1.1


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
