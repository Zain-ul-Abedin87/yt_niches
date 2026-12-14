"""Benchmark local Ollama models on this laptop before choosing one.

Never downloads anything: it tests only models already shown by `ollama list`
and prints the pull command for any candidate that is missing.

    .\\.venv\\Scripts\\python.exe scripts\\benchmark_llm.py --out llm_benchmark.json

Default candidate: qwen3:4b-instruct-2507-q4_K_M only (plain qwen3:4b is the thinking-only build) (8B is not evaluated unless you pass it).

What it measures per model (3 trials by default):
  - VRAM fit: size vs size_vram from /api/ps (100% GPU or spilled to CPU RAM)
  - load time, generation speed (eval_count / eval_duration)
  - JSON validity against the schema
  - grounding: every cited evidence ID exists, and every number in the
    output appears in the evidence (no invented statistics)
  - response quality: 3 distinct ideas, sensible title length, a reason for
    each, no clickbait/misleading phrases; generated text is saved for review
  - GPU memory from nvidia-smi (part of the NVIDIA driver) before load, while
    loaded and after unload, if nvidia-smi is on PATH
The evidence is a SYNTHETIC fixture, not real YouTube data.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVIDENCE = [
    {"id": "E1", "type": "video", "title": "Why Most Bug-Out Bags Fail in the First 24 Hours",
     "channel": "Synthetic Channel A", "views": 412000, "age_days": 9, "outlier_ratio": 6.1},
    {"id": "E2", "type": "video", "title": "I Tested 5 Water Filters on Swamp Water",
     "channel": "Synthetic Channel B", "views": 188000, "age_days": 21, "outlier_ratio": 3.4},
    {"id": "E3", "type": "comment_question", "text": "Which filter actually removes viruses, not just bacteria?",
     "on_video": "E2", "similar_questions": 37},
    {"id": "E4", "type": "keyword", "term": "bug out bag checklist", "recent_competing_videos": 12,
     "median_views_recent": 54000, "label": "estimate"},
    {"id": "E5", "type": "gap", "topic": "virus-rated water purification for preppers",
     "recent_videos_found": 2, "demand_signal": "E3"},
    {"id": "E6", "type": "video", "title": "Winter Car Survival Kit Mistakes",
     "channel": "Synthetic Channel C", "views": 96000, "age_days": 40, "outlier_ratio": 1.1},
]
EVIDENCE_IDS = {e["id"] for e in EVIDENCE}

SCHEMA = {
    "type": "object",
    "properties": {
        "ideas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                    "reason": {"type": "string"},
                },
                "required": ["title", "evidence_ids", "reason"],
            },
        }
    },
    "required": ["ideas"],
}

PROMPT = (
    "You are a YouTube research assistant. Use ONLY the evidence below. "
    "Propose exactly 3 video ideas for a survival channel. For each give a title, the evidence_ids "
    "you relied on, and a one-sentence reason. Do not state any number that is not in the evidence. "
    "Do not invent statistics, channels or facts.\n\nEVIDENCE:\n" + json.dumps(EVIDENCE, indent=1)
)

_NUM = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(text)}


EVIDENCE_NUMBERS = _numbers(json.dumps(EVIDENCE)) | {"3"}  # "3 ideas" is allowed


def score_output(raw: str) -> dict[str, Any]:
    """Pure function: grade one model response. Used by tests."""
    result = {"json_valid": False, "ideas": 0, "unknown_evidence_ids": [], "uncited_ideas": 0,
              "invented_numbers": [], "grounded": False}
    try:
        data = json.loads(raw)
        ideas = data["ideas"]
        assert isinstance(ideas, list)
    except Exception:
        return result
    result["json_valid"] = True
    result["ideas"] = len(ideas)
    for idea in ideas:
        ids = idea.get("evidence_ids") or []
        if not ids:
            result["uncited_ideas"] += 1
        result["unknown_evidence_ids"] += [i for i in ids if i not in EVIDENCE_IDS]
        text = f"{idea.get('title', '')} {idea.get('reason', '')}"
        # strip evidence IDs like E3 before looking for numbers
        text = re.sub(r"\bE\d+\b", "", text)
        result["invented_numbers"] += sorted(_numbers(text) - EVIDENCE_NUMBERS)
    result["grounded"] = (result["ideas"] == 3 and not result["unknown_evidence_ids"]
                          and result["uncited_ideas"] == 0 and not result["invented_numbers"])
    return result


BANNED_PHRASES = ("you won't believe", "shocking", "gone wrong", "100% guaranteed", "secret they", "must watch")


def quality_checks(raw: str) -> dict[str, Any]:
    """Editorial checks on one response (pure, tested). Not a CTR prediction."""
    out = {"distinct_titles": False, "title_lengths_ok": False, "reasons_present": False,
           "no_banned_phrases": False, "titles": []}
    try:
        ideas = json.loads(raw)["ideas"]
    except Exception:
        return out
    titles = [str(i.get("title", "")).strip() for i in ideas]
    out["titles"] = titles
    out["distinct_titles"] = len({t.lower() for t in titles}) == len(titles) == 3
    out["title_lengths_ok"] = all(20 <= len(t) <= 100 for t in titles)
    out["reasons_present"] = all(len(str(i.get("reason", "")).strip()) >= 15 for i in ideas)
    low = " ".join(titles).lower()
    out["no_banned_phrases"] = not any(b in low for b in BANNED_PHRASES)
    out["passed"] = all(out[k] for k in ("distinct_titles", "title_lengths_ok", "reasons_present", "no_banned_phrases"))
    return out


def gpu_memory() -> dict[str, Any] | None:
    """Reads nvidia-smi if present; never installs anything."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        line = subprocess.run(
            [exe, "--query-gpu=name,memory.used,memory.total,driver_version", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=15, check=True).stdout.strip().splitlines()[0]
        name, used, total, driver = [x.strip() for x in line.split(",")]
        return {"gpu": name, "used_mib": int(used), "total_mib": int(total), "driver": driver}
    except Exception as exc:  # report, don't crash the benchmark
        return {"error": repr(exc)}


SHOW_KEYS = ("block_count", "attention.head_count", "attention.head_count_kv", "attention.key_length",
             "attention.value_length", "context_length", "embedding_length")


def model_identity(http: httpx.Client, base: str, model: str) -> dict[str, Any]:
    """What was actually tested: digest, quantization and the architecture numbers that decide KV-cache size.
    Read-only (/api/show). A failure is reported, never fatal."""
    out: dict[str, Any] = {}
    try:
        tags = http.get(f"{base}/api/tags").json().get("models", [])
        tag = next((m for m in tags if m.get("name") in (model, f"{model}:latest")), {})
        out["digest"] = tag.get("digest")
        out["size_on_disk_gb"] = round(tag["size"] / 1e9, 2) if tag.get("size") else None
        show = http.post(f"{base}/api/show", json={"model": model}).json()
        d = show.get("details") or {}
        out.update({k: d.get(k) for k in ("family", "parameter_size", "quantization_level", "format")})
        info = show.get("model_info") or {}
        arch = info.get("general.architecture", "")
        out["architecture"] = arch
        out["model_info"] = {k: info.get(f"{arch}.{k}") for k in SHOW_KEYS}
        out["capabilities"] = show.get("capabilities")
        out["template_has_think_tags"] = "<think>" in (show.get("template") or "")
    except Exception as exc:  # identity is evidence, not a precondition
        out["error"] = repr(exc)
    return out


def thinking_leak(body: dict[str, Any]) -> bool:
    """True if the model reasoned despite think=False (wastes tokens and VRAM time)."""
    msg = body.get("message") or {}
    return bool((msg.get("thinking") or "").strip()) or "<think>" in (msg.get("content") or "")


def benchmark_model(http: httpx.Client, base: str, model: str, trials: int, num_ctx: int,
                    num_predict: int = 1024) -> dict[str, Any]:
    runs = []
    identity = model_identity(http, base, model)
    vram_before = gpu_memory()
    vram_loaded = None
    for i in range(trials):
        t0 = time.perf_counter()
        r = http.post(f"{base}/api/chat", json={
            "model": model, "stream": False, "think": False, "format": SCHEMA, "keep_alive": "2m",
            "options": {"num_ctx": num_ctx, "temperature": 0.2, "num_predict": num_predict},
            "messages": [{"role": "user", "content": PROMPT}],
        })
        r.raise_for_status()
        body = r.json()
        wall = time.perf_counter() - t0
        eval_s = (body.get("eval_duration") or 0) / 1e9
        prompt_s = (body.get("prompt_eval_duration") or 0) / 1e9
        runs.append({
            "trial": i + 1,
            "wall_s": round(wall, 2),
            "load_s": round((body.get("load_duration") or 0) / 1e9, 2),
            "tokens_per_s": round(body["eval_count"] / eval_s, 1) if eval_s else None,
            "prompt_tokens": body.get("prompt_eval_count"),
            "prompt_tokens_per_s": round(body["prompt_eval_count"] / prompt_s, 1)
            if prompt_s and body.get("prompt_eval_count") else None,
            "output_tokens": body.get("eval_count"),
            "done_reason": body.get("done_reason"),
            "thinking_leak": thinking_leak(body),
            "score": score_output(body.get("message", {}).get("content", "")),
            "quality": quality_checks(body.get("message", {}).get("content", "")),
            "response": body.get("message", {}).get("content", "")[:4000],
        })
        if vram_loaded is None:
            vram_loaded = gpu_memory()
    ps = http.get(f"{base}/api/ps").json().get("models", [])
    loaded = next((m for m in ps if m.get("name") == model or m.get("model") == model), None)
    fit = None
    if loaded and loaded.get("size"):
        fit = {"size_gb": round(loaded["size"] / 1e9, 2), "size_vram_gb": round(loaded["size_vram"] / 1e9, 2),
               "size_system_ram_gb": round((loaded["size"] - loaded["size_vram"]) / 1e9, 2),
               "context_length": loaded.get("context_length"),
               "gpu_percent": round(100 * loaded["size_vram"] / loaded["size"]),
               "quantization": (loaded.get("details") or {}).get("quantization_level")}
    # Free the VRAM before the next model.
    http.post(f"{base}/api/chat", json={"model": model, "messages": [], "keep_alive": 0})
    time.sleep(2)
    vram_after = gpu_memory()
    speeds = [r["tokens_per_s"] for r in runs if r["tokens_per_s"]]
    return {
        "model": model, "identity": identity, "num_ctx": num_ctx, "num_predict": num_predict, "memory_fit": fit, "runs": runs,
        "thinking_leak_runs": sum(r["thinking_leak"] for r in runs),
        "median_tokens_per_s": sorted(speeds)[len(speeds) // 2] if speeds else None,
        "grounded_runs": sum(r["score"]["grounded"] for r in runs),
        "quality_passed_runs": sum(bool(r["quality"].get("passed")) for r in runs), "trials": trials,
        "nvidia_smi": {"before_load": vram_before, "while_loaded": vram_loaded, "after_unload": vram_after},
    }


def verdict(res: dict[str, Any], min_tps: float) -> str:
    fit = res.get("memory_fit") or {}
    if res["grounded_runs"] < res["trials"]:
        return "REJECT: not grounded in every trial"
    if res.get("quality_passed_runs", res["trials"]) < res["trials"]:
        return "REJECT: failed editorial quality checks"
    if res.get("thinking_leak_runs"):
        return "REJECT: reasoned despite think=false (check which weights the tag points to)"
    if (res["median_tokens_per_s"] or 0) < min_tps:
        return f"REJECT: slower than {min_tps} tokens/s"
    if fit.get("gpu_percent", 0) < 100:
        return "USABLE WITH CAUTION: partly on CPU/RAM (slower, uses system RAM)"
    return "PASS: fully on GPU, grounded, fast enough"


def main() -> int:
    from backend.app.config import get_settings

    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=s.llm_candidate_models)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--num-ctx", type=int, default=s.llm_num_ctx)
    ap.add_argument("--num-predict", type=int, default=1024)
    ap.add_argument("--min-tps", type=float, default=10.0)
    ap.add_argument("--out", default="llm_benchmark.json")
    args = ap.parse_args()

    base = s.ollama_base_url.rstrip("/")
    http = httpx.Client(timeout=s.llm_timeout_seconds)
    try:
        installed = {m["name"] for m in http.get(f"{base}/api/tags").json().get("models", [])}
    except httpx.HTTPError as exc:
        print(f"Ollama not reachable at {base}: {exc}", file=sys.stderr)
        return 1

    report: dict[str, Any] = {"note": "evidence is synthetic; measures fit, speed and grounding only",
                              "results": [], "missing": []}
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        if model not in installed and f"{model}:latest" not in installed:
            report["missing"].append({"model": model, "to_install_after_approval": f"ollama pull {model}"})
            continue
        res = benchmark_model(http, base, model, args.trials, args.num_ctx, args.num_predict)
        res["verdict"] = verdict(res, args.min_tps)
        report["results"].append(res)
        print(f"{model}: {res['verdict']} | {res['median_tokens_per_s']} tok/s | fit {res['memory_fit']}")

    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report: {Path(args.out).resolve()}")
    if report["missing"]:
        print("Not installed (nothing was downloaded):", ", ".join(m["model"] for m in report["missing"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
