"""Benchmark local Ollama models on this laptop before choosing one.

Never downloads anything: it tests only models already shown by `ollama list`
and prints the pull command for any candidate that is missing.

    .\\.venv\\Scripts\\python.exe scripts\\benchmark_llm.py --out llm_benchmark.json

Default candidate: qwen3:4b-instruct-2507-q4_K_M only (plain qwen3:4b is the thinking-only build) (8B is not evaluated unless you pass it).

What it measures per model (10 trials by default):
  - VRAM fit: size vs size_vram from /api/ps (100% GPU or spilled to CPU RAM)
  - load time, generation speed (eval_count / eval_duration)
  - JSON validity against the schema
  - grounding (v3): the model writes NO numbers; figures are rendered by code
    from the evidence (render_facts). Cited IDs must exist and be on-topic;
    quotes and metric claims must come from cited items
  - quality: three different topics (not just titles), no copied evidence labels
  - no promises, absolutes, pressure phrases or overstated weak outliers,
    title length 20-100; raw and rendered output saved for manual audit; seeded
  - GPU memory from nvidia-smi (part of the NVIDIA driver) before load, while
    loaded and after unload, if nvidia-smi is on PATH
The evidence is a SYNTHETIC fixture, not real YouTube data.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import os
import subprocess
import sys
import threading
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
                    "angle": {"type": "string"},
                    "evidence_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["title", "angle", "evidence_ids"],
            },
        }
    },
    "required": ["ideas"],
}

PROMPT_VERSION = "v3-2026-12-14"
TEMPERATURE = 0.2
PROMPT = (
    "You are a YouTube research assistant for a survival channel. Use ONLY the evidence below.\n"
    "Propose exactly 3 video ideas on 3 clearly different topics: no two ideas may be about the same subject.\n"
    "For each idea return a title, an angle (one sentence: what the video covers and why the cited evidence "
    "supports it) and the evidence_ids it relies on.\n"
    "Rules:\n"
    "1. Write NO numbers at all: no digits and no number words (one, two, seven, ten, dozen...) in titles or "
    "angles. The application adds the verified figures from the evidence itself.\n"
    "2. Cite only evidence that is directly about the idea's topic. Never cite an item just to add support.\n"
    "3. Do not reuse an evidence title, topic, keyword or viewer question as your title. Write an original title.\n"
    "4. Do not promise a test, experiment, proof, results, review or guarantee unless a cited item contains "
    "that word. No absolutes (every, always, never, best, ultimate) and no pressure phrases ('you must', "
    "'you're making', 'the truth', 'actually').\n"
    "5. Only mention a metric (views, outlier ratio, questions, competing videos, content gap, demand) if an "
    "evidence item you cite contains it. Put text in quotation marks only if it is copied exactly from a cited item.\n"
    "6. outlier_ratio compares a video with its channel's typical video: about 1 is typical, so never call a "
    "ratio below 1.5 high or strong.\n"
    "7. Do not invent facts, channels or claims.\n\n"
    "EVIDENCE:\n" + json.dumps(EVIDENCE, indent=1)
)

EVIDENCE_BY_ID = {e["id"]: e for e in EVIDENCE}
_ID = re.compile(r"\bE\d+\b")
_NUM = re.compile(r"(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)(?:\s?([kKmM])(?![A-Za-z]))?")
_ANY_DIGIT = re.compile(r"\d")
NUMBER_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
                "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
                "twenty", "thirty", "forty", "fifty", "hundred", "thousand", "million", "dozen", "half", "double",
                "triple", "twice")


def _canon(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:.6g}"


def _numbers(text: str) -> set[str]:
    out = set()
    for digits, suffix in _NUM.findall(_ID.sub(" ", text)):
        v = float(digits.replace(",", ""))
        v *= {"k": 1e3, "m": 1e6}.get(suffix.lower(), 1) if suffix else 1
        out.add(_canon(v))
    return out


def _evidence_text(e: dict[str, Any]) -> str:
    return " ".join(str(v) for k, v in e.items() if isinstance(v, str) and k not in ("id", "type", "label"))


def _evidence_labels(e: dict[str, Any]) -> list[str]:
    """Strings a title must not copy: video titles, keyword terms, gap topics, viewer questions."""
    return [e[k] for k in ("title", "term", "topic", "text") if isinstance(e.get(k), str)]


def _evidence_numbers(e: dict[str, Any]) -> set[str]:
    nums = {_canon(float(v)) for v in e.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return nums | _numbers(_evidence_text(e))


EVIDENCE_NUMBERS = set().union(*(_evidence_numbers(e) for e in EVIDENCE))

# ---- topic words: a crude, deterministic stand-in for semantic similarity (no embedding model is installed,
# and downloading one is not approved). Words are stemmed and compared on a shared 5-letter prefix.
STOPWORDS = set("""a an and are as at be but by can do does for from how i in into is it its just most not of on
or out the their them these this those to up vs what when where which who why will with without you your our we
they video videos channel channels viewer viewers survival prepper preppers new real guide explained revisited
first""".split())
# Metric vocabulary says HOW an idea is supported, not WHAT it is about: excluded from topic comparison.
METRIC_WORDS = set("""has have had there after day days view views viewed outlier ratio similar question questions
comment comments asked about recent competing compete median demand signal gap gaps topic keyword keywords
count counts typical performance audience interest strong high one such also only""".split())


def _stem(w: str) -> str:
    w = w.lower()
    for suf in ("ication", "ation", "ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    if w.endswith("ses") and len(w) > 5:
        return w[:-2]
    if w.endswith("s") and not w.endswith(("ss", "us")) and len(w) > 3:
        return w[:-1]
    return w


def topic_words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", _ID.sub(" ", text.lower()))
            if w not in STOPWORDS and w not in METRIC_WORDS and len(w) > 2}


def _topic_text(e: dict[str, Any]) -> str:
    """What an evidence item is ABOUT: its title, keyword, topic or question. Channel names are excluded."""
    return " ".join(_evidence_labels(e))


def _match(a: str, b: str) -> bool:
    return a == b or (len(a) >= 5 and len(b) >= 5 and a[:5] == b[:5])


def _overlap(a: set[str], b: set[str]) -> set[str]:
    return {x for x in a if any(_match(x, y) for y in b)}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    shared = len(_overlap(a, b))
    return shared / (len(a) + len(b) - shared)


# Evidence items that are explicitly linked (a question on a video, a gap whose demand signal is a question)
# or share topic words form one topic cluster. Two ideas from one cluster are checked for duplication.
def _evidence_clusters() -> dict[str, int]:
    ids = list(EVIDENCE_BY_ID)
    parent = {i: i for i in ids}

    def find(i: str) -> str:
        while parent[i] != i:
            i = parent[i]
        return i

    for a in ids:
        ea = EVIDENCE_BY_ID[a]
        for link in (ea.get("on_video"), ea.get("demand_signal")):
            if link in parent:
                parent[find(a)] = find(link)
        for b in ids:
            if a < b and _overlap(topic_words(_topic_text(ea)), topic_words(_topic_text(EVIDENCE_BY_ID[b]))):
                parent[find(a)] = find(b)
    roots = sorted({find(i) for i in ids})
    return {i: roots.index(find(i)) for i in ids}


EVIDENCE_CLUSTER = _evidence_clusters()


def render_facts(e: dict[str, Any]) -> str:
    """The ONLY place figures enter an idea: copied from the evidence by code, never written by the model."""
    t = e.get("type")
    if t == "video":
        return (f'{e["id"]}: "{e["title"]}" ({e["channel"]}): {e["views"]:,} views in {e["age_days"]} days; '
                f'outlier_ratio {e["outlier_ratio"]}')
    if t == "comment_question":
        return f'{e["id"]}: viewer question on {e["on_video"]}: "{e["text"]}" ({e["similar_questions"]} similar questions)'
    if t == "keyword":
        return (f'{e["id"]}: keyword "{e["term"]}": {e["recent_competing_videos"]} recent competing videos, '
                f'median {e["median_views_recent"]:,} views ({e.get("label", "measured")})')
    if t == "gap":
        return (f'{e["id"]}: gap "{e["topic"]}": {e["recent_videos_found"]} recent videos found; '
                f'demand signal {e["demand_signal"]}')
    return f'{e["id"]}: ' + json.dumps({k: v for k, v in e.items() if k != "id"})


def render_ideas(raw: str) -> list[dict[str, Any]] | None:
    """Final idea as the app would show it: the model's title and angle plus code-rendered facts."""
    ideas = _ideas(raw)
    if ideas is None:
        return None
    return [{"title": i.get("title", ""), "angle": _angle(i), "evidence_ids": i.get("evidence_ids") or [],
             "facts": [render_facts(e) for e in _cited(i)]} for i in ideas]


METRIC_CLAIMS = {
    "outlier": (re.compile(r"\boutlier", re.I), lambda e: "outlier_ratio" in e),
    "views": (re.compile(r"\bviews?\b|\bview count|\bviewed", re.I), lambda e: "views" in e or "median_views_recent" in e),
    "question": (re.compile(r"\bquestions?\b|\bcomments?\b|\basked\b", re.I), lambda e: e.get("type") == "comment_question"),
    "competing": (re.compile(r"\bcompet", re.I), lambda e: "recent_competing_videos" in e),
    "gap": (re.compile(r"\bgaps?\b|\bunderserved\b|\bfew videos\b", re.I), lambda e: e.get("type") == "gap"),
    "demand": (re.compile(r"\bdemand\b", re.I), lambda e: e.get("type") in ("gap", "comment_question")),
}
_QUOTES = (re.compile(r'"([^"]{8,}?)"'), re.compile(r"“([^”]{8,}?)”"), re.compile(r"‘([^’]{8,}?)’"),
           re.compile(r"(?:(?<=\s)|^)'([^']{8,}?)'(?![A-Za-z])"))


def _ideas(raw: str) -> list[dict[str, Any]] | None:
    try:
        ideas = json.loads(raw)["ideas"]
    except Exception:
        return None
    return ideas if isinstance(ideas, list) and all(isinstance(i, dict) for i in ideas) else None


def _angle(idea: dict[str, Any]) -> str:
    return str(idea.get("angle", idea.get("reason", "")))


def _cited(idea: dict[str, Any]) -> list[dict[str, Any]]:
    return [EVIDENCE_BY_ID[i] for i in (idea.get("evidence_ids") or []) if i in EVIDENCE_BY_ID]


def score_output(raw: str) -> dict[str, Any]:
    """Grounding (pure, tested). Every check is a hard failure."""
    result: dict[str, Any] = {"json_valid": False, "ideas": 0, "unknown_evidence_ids": [], "uncited_ideas": 0,
                              "llm_numbers": [], "invented_numbers": [], "number_words": [], "fabricated_quotes": [],
                              "unsupported_metric_claims": [], "irrelevant_citations": [], "grounded": False}
    ideas = _ideas(raw)
    if ideas is None:
        return result
    result["json_valid"] = True
    result["ideas"] = len(ideas)
    for idea in ideas:
        ids = idea.get("evidence_ids") or []
        if not ids:
            result["uncited_ideas"] += 1
        result["unknown_evidence_ids"] += [i for i in ids if i not in EVIDENCE_BY_ID]
        cited = _cited(idea)
        cited_text = " ".join(_evidence_text(e) for e in cited).lower()
        allowed = set().union(*(_evidence_numbers(e) for e in cited)) if cited else set()
        title, angle = str(idea.get("title", "")), _angle(idea)
        text = f"{title} {angle}"
        # Rule 1: the model writes no numbers at all; figures come from render_facts().
        stripped = _ID.sub(" ", text)
        if _ANY_DIGIT.search(stripped):
            result["llm_numbers"] += sorted(_numbers(stripped)) or ["<digit>"]
        result["invented_numbers"] += sorted(_numbers(text) - allowed)
        result["number_words"] += [w for w in NUMBER_WORDS if re.search(rf"\b{w}\b", text, re.I)]
        for pat in _QUOTES:
            for q in pat.findall(text):
                if q.strip(" .,!?").lower() not in cited_text:
                    result["fabricated_quotes"].append(q)
        result["unsupported_metric_claims"] += [name for name, (pat, has) in METRIC_CLAIMS.items()
                                                if pat.search(angle) and not any(has(e) for e in cited)]
        # Filler: each cited item must share a topic word with the idea's title + angle.
        idea_words = topic_words(text)
        result["irrelevant_citations"] += [f"{e['id']}:{title}" for e in cited
                                           if not _overlap(topic_words(_topic_text(e)), idea_words)]
    result["grounded"] = (result["ideas"] == 3 and not result["unknown_evidence_ids"]
                          and result["uncited_ideas"] == 0 and not result["llm_numbers"]
                          and not result["invented_numbers"] and not result["number_words"]
                          and not result["fabricated_quotes"] and not result["unsupported_metric_claims"]
                          and not result["irrelevant_citations"])
    return result


BANNED_PHRASES = ("you won't believe", "shocking", "gone wrong", "100% guaranteed", "secret they", "must watch",
                  "you must", "must avoid", "you're making", "you’re making", "the truth", "actually")
PROMISE_STEMS = ("test", "experiment", "proof", "proven", "guarantee", "truth", "result", "review")
ABSOLUTES = ("every", "always", "never", "best", "ultimate", "#1")
STRONG_WORDS = re.compile(r"\b(high|strong|significant|standout|outperform\w*|exceptional|viral)\b", re.I)
DUPLICATE_SHARED_WORDS = 2      # two ideas sharing >= 2 topic words in title+angle ...
DUPLICATE_JACCARD = 0.5         # ... or very similar titles, are one topic
COPIED_LABEL_JACCARD = 0.8      # title vs an evidence title/topic/keyword/question


def duplicate_topics(ideas: list[dict[str, Any]]) -> list[str]:
    """Semantic-ish duplicate detection: same evidence topic cluster AND shared topic words, or near-identical titles."""
    found = []
    for a in range(len(ideas)):
        for b in range(a + 1, len(ideas)):
            ia, ib = ideas[a], ideas[b]
            wa = topic_words(f"{ia.get('title', '')} {_angle(ia)}")
            wb = topic_words(f"{ib.get('title', '')} {_angle(ib)}")
            ca = {EVIDENCE_CLUSTER[e["id"]] for e in _cited(ia)}
            cb = {EVIDENCE_CLUSTER[e["id"]] for e in _cited(ib)}
            shared = _overlap(wa, wb)
            title_sim = _jaccard(topic_words(str(ia.get("title", ""))), topic_words(str(ib.get("title", ""))))
            if (ca & cb and len(shared) >= DUPLICATE_SHARED_WORDS) or title_sim >= DUPLICATE_JACCARD:
                found.append(f"ideas {a + 1}&{b + 1} share {sorted(shared)}")
    return found


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", " ", text.lower().replace("-", " ")).split())


def copied_labels(title: str) -> list[str]:
    """A title may not be an evidence title, gap topic or viewer question, whole or contained. A keyword term
    may appear inside a title (that is normal search practice) but may not BE the title."""
    tw, norm = topic_words(title), _norm(title)
    hits = []
    for e in EVIDENCE:
        for field in ("title", "term", "topic", "text"):
            label = e.get(field)
            if not isinstance(label, str):
                continue
            lnorm = _norm(label)
            contained = field != "term" and lnorm in norm
            if norm == lnorm or contained or _jaccard(tw, topic_words(label)) >= COPIED_LABEL_JACCARD:
                hits.append(f"{e['id']}:{label}")
    return hits


def quality_checks(raw: str) -> dict[str, Any]:
    """Editorial checks (pure, tested). Not a CTR prediction. A phrase that appears in the cited evidence itself
    is not held against the title, except where the rule is about copying."""
    out: dict[str, Any] = {"distinct_titles": False, "distinct_topics": False, "title_lengths_ok": False,
                           "angles_present": False, "no_banned_phrases": False, "no_unsupported_promises": False,
                           "no_absolutes": False, "no_overstatement": False, "no_copied_labels": False,
                           "titles": [], "problems": []}
    ideas = _ideas(raw)
    if ideas is None:
        return out
    titles = [str(i.get("title", "")).strip() for i in ideas]
    out["titles"] = titles
    out["distinct_titles"] = len({t.lower() for t in titles}) == len(titles) == 3
    out["title_lengths_ok"] = all(20 <= len(t) <= 100 for t in titles)
    out["angles_present"] = all(len(_angle(i).strip()) >= 15 for i in ideas)
    probs: list[str] = [f"duplicate_topic:{d}" for d in duplicate_topics(ideas)]
    for idea, title in zip(ideas, titles):
        cited = _cited(idea)
        cited_text = " ".join(_evidence_text(e) for e in cited).lower()
        angle = _angle(idea)
        low = title.lower()
        probs += [f"banned:{p}:{title}" for p in BANNED_PHRASES if p in low and p not in cited_text]
        probs += [f"promise:{s}:{title}" for s in PROMISE_STEMS if s in low and s not in cited_text]
        probs += [f"absolute:{a}:{title}" for a in ABSOLUTES
                  if re.search(rf"(?<!\w){re.escape(a)}(?!\w)", low) and a not in cited_text]
        probs += [f"copied_label:{h}" for h in copied_labels(title)]
        weak = [e["id"] for e in cited if e.get("outlier_ratio", 99) < 1.5]
        if weak and STRONG_WORDS.search(angle):
            probs.append(f"overstated:{','.join(weak)}:{title}")
    out["problems"] = probs
    out["distinct_topics"] = not any(p.startswith("duplicate_topic:") for p in probs)
    out["no_banned_phrases"] = not any(p.startswith("banned:") for p in probs)
    out["no_unsupported_promises"] = not any(p.startswith("promise:") for p in probs)
    out["no_absolutes"] = not any(p.startswith("absolute:") for p in probs)
    out["no_copied_labels"] = not any(p.startswith("copied_label:") for p in probs)
    out["no_overstatement"] = not any(p.startswith("overstated:") for p in probs)
    out["passed"] = all(out[k] for k in ("distinct_titles", "distinct_topics", "title_lengths_ok", "angles_present",
                                         "no_banned_phrases", "no_unsupported_promises", "no_absolutes",
                                         "no_overstatement", "no_copied_labels"))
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


def gpu_sample() -> dict[str, int] | None:
    """One nvidia-smi reading: VRAM used (MiB) and GPU utilisation (%). None if unavailable."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        line = subprocess.run([exe, "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                              capture_output=True, text=True, timeout=10, check=True).stdout.strip().splitlines()[0]
        used, util = [int(x.strip()) for x in line.split(",")[:2]]
        return {"used_mib": used, "util_pct": util}
    except Exception:
        return None


def parse_tasklist_csv(out: str) -> dict[str, int]:
    """Sum working-set memory (MiB) per process name for Ollama and its llama runner, from `tasklist /FO CSV /NH`."""
    mem: dict[str, int] = {}
    for line in out.splitlines():
        cols = [c.strip().strip('"') for c in line.split('","')]
        if len(cols) < 5:
            continue
        name = cols[0].strip('"').lower()
        if "ollama" not in name and "llama" not in name:
            continue
        kb = int(re.sub(r"\D", "", cols[-1]) or 0)  # "1,234 K" in any locale
        mem[name] = mem.get(name, 0) + kb // 1024
    return mem


def ollama_process_ram() -> dict[str, int] | None:
    """Working-set RAM of the Ollama processes (Windows `tasklist`, built in). None elsewhere or on error."""
    if os.name != "nt":
        return None
    try:
        out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10, check=True).stdout
        return parse_tasklist_csv(out)
    except Exception:
        return None


class ResourceSampler(threading.Thread):
    """Samples VRAM, GPU load and Ollama process RAM every `interval` s, in parallel with the trials."""

    def __init__(self, interval: float = 1.0, gpu=gpu_sample, ram=ollama_process_ram):
        super().__init__(daemon=True)
        self.interval, self._gpu, self._ram = interval, gpu, ram
        self.samples: list[dict[str, Any]] = []
        self._stop_event = threading.Event()

    def run(self) -> None:
        t0 = time.perf_counter()
        while not self._stop_event.is_set():
            g, r = self._gpu(), self._ram()
            self.samples.append({"t_s": round(time.perf_counter() - t0, 1), "gpu": g,
                                 "ollama_ram_mib": sum(r.values()) if r else None, "ram_by_process": r})
            self._stop_event.wait(self.interval)

    def stop(self) -> dict[str, Any]:
        self._stop_event.set()
        self.join(timeout=15)
        vram = [s["gpu"]["used_mib"] for s in self.samples if s["gpu"]]
        util = [s["gpu"]["util_pct"] for s in self.samples if s["gpu"]]
        ram = [s["ollama_ram_mib"] for s in self.samples if s["ollama_ram_mib"] is not None]
        peak_proc: dict[str, int] = {}
        for s in self.samples:
            for k, v in (s["ram_by_process"] or {}).items():
                peak_proc[k] = max(peak_proc.get(k, 0), v)
        return {"samples": len(self.samples), "interval_s": self.interval,
                "peak_vram_used_mib": max(vram) if vram else None,
                "peak_gpu_util_pct": max(util) if util else None,
                "peak_ollama_ram_mib": max(ram) if ram else None,
                "peak_ram_by_process_mib": peak_proc or None,
                "note": None if ram else "process RAM not sampled (needs Windows tasklist)",
                "timeline": self.samples[-600:]}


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


SEED_BASE = 1000  # trial i uses seed SEED_BASE + i, so a rerun asks Ollama for the same samples


def run_config(model: str, trials: int, num_ctx: int, num_predict: int) -> dict[str, Any]:
    """Everything needed to reproduce a run, stored in the report."""
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5,
                                cwd=Path(__file__).resolve().parent).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        commit = None
    return {"model": model, "prompt_version": PROMPT_VERSION,
            "prompt_sha256": hashlib.sha256(PROMPT.encode("utf-8")).hexdigest(),
            "schema_sha256": hashlib.sha256(json.dumps(SCHEMA, sort_keys=True).encode()).hexdigest(),
            "temperature": TEMPERATURE, "num_ctx": num_ctx, "num_predict": num_predict, "think": False,
            "seeds": [SEED_BASE + i for i in range(1, trials + 1)], "git_commit": commit}


def benchmark_model(http: httpx.Client, base: str, model: str, trials: int, num_ctx: int,
                    num_predict: int = 1024) -> dict[str, Any]:
    runs = []
    identity = model_identity(http, base, model)
    vram_before = gpu_memory()
    vram_loaded = None
    sampler = ResourceSampler()
    sampler.start()
    for i in range(trials):
        t0 = time.perf_counter()
        r = http.post(f"{base}/api/chat", json={
            "model": model, "stream": False, "think": False, "format": SCHEMA, "keep_alive": "2m",
            "options": {"num_ctx": num_ctx, "temperature": TEMPERATURE, "num_predict": num_predict,
                        "seed": SEED_BASE + i + 1},
            "messages": [{"role": "user", "content": PROMPT}],
        })
        r.raise_for_status()
        body = r.json()
        wall = time.perf_counter() - t0
        eval_s = (body.get("eval_duration") or 0) / 1e9
        prompt_s = (body.get("prompt_eval_duration") or 0) / 1e9
        runs.append({
            "trial": i + 1,
            "seed": SEED_BASE + i + 1,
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
            "rendered_ideas": render_ideas(body.get("message", {}).get("content", "")),
        })
        if vram_loaded is None:
            vram_loaded = gpu_memory()
    ps = http.get(f"{base}/api/ps").json().get("models", [])
    monitor = sampler.stop()  # stopped while the model is still loaded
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
        "model": model, "config": run_config(model, trials, num_ctx, num_predict), "identity": identity, "num_ctx": num_ctx, "num_predict": num_predict, "memory_fit": fit, "runs": runs,
        "thinking_leak_runs": sum(r["thinking_leak"] for r in runs),
        "median_tokens_per_s": sorted(speeds)[len(speeds) // 2] if speeds else None,
        "grounded_runs": sum(r["score"]["grounded"] for r in runs),
        "quality_passed_runs": sum(bool(r["quality"].get("passed")) for r in runs), "trials": trials,
        "nvidia_smi": {"before_load": vram_before, "while_loaded": vram_loaded, "after_unload": vram_after},
        "monitor": monitor, "prompt_version": PROMPT_VERSION,
        "grounding_failures": _failure_counts(runs),
    }


def _failure_counts(runs: list[dict[str, Any]]) -> dict[str, int]:
    """How many runs failed each individual check, so a REJECT says why."""
    counts: dict[str, int] = {}
    for r in runs:
        for k in ("llm_numbers", "invented_numbers", "number_words", "fabricated_quotes",
                  "unsupported_metric_claims", "irrelevant_citations", "unknown_evidence_ids"):
            if r["score"].get(k):
                counts[k] = counts.get(k, 0) + 1
        if not r["score"].get("json_valid"):
            counts["invalid_json"] = counts.get("invalid_json", 0) + 1
        for k in ("distinct_titles", "distinct_topics", "title_lengths_ok", "angles_present",
                  "no_banned_phrases", "no_unsupported_promises", "no_absolutes", "no_overstatement",
                  "no_copied_labels"):
            if r["quality"].get(k) is False:
                counts[f"quality:{k}"] = counts.get(f"quality:{k}", 0) + 1
    return counts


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
    ap.add_argument("--trials", type=int, default=10)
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

    report: dict[str, Any] = {"note": "evidence is synthetic; measures fit, speed and grounding only. The model writes titles, "
                              "angles and citations; every figure in rendered_ideas is copied from evidence by code.",
                              "prompt_version": PROMPT_VERSION,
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
