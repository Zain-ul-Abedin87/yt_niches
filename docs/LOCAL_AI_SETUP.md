# Local AI setup: HP Victus 15-fa1xxx

**Status (2026-12-14, decision):** Ollama 0.40.22 and `qwen3:4b-instruct-2507-q4_K_M` are **installed but unused**. After 4 benchmarks (33 trials, 0 usable outputs; reports in `docs/benchmarks/`), the LLM is removed from idea and title generation. The app uses code-built topic cards instead (`docs/TOPIC_CARDS.md`). `YTI_LLM_ENABLED` defaults to `false`, and no feature may call Ollama.
- Do not uninstall Ollama or delete the model.
- No comment-classification benchmark until you approve one.
- No other model is to be downloaded.

The sections below are the historical record of the setup and the benchmarks.

## Your laptop: reported results (2026-12-14)

| Item | Your result | What it means |
|---|---|---|
| Ollama | **0.40.22** | Release tag `v0.40.22` exists in github.com/ollama/ollama. Every source fact below was re-checked **at that tag**, not at `main`. |
| GPU | RTX 3050 Laptop, 6 GB, CUDA, compute 8.6 | Listed under 8.6 "GeForce RTX 30xx … `RTX 3050`" in `docs/gpu.mdx` |
| Driver | 621.24 | Ollama needs 550 or newer (`docs/gpu.mdx`), so this is fine |
| VRAM free at startup | **5 GB of 6 GB** | About 1 GB is already used before any model loads. Everything below is sized for **5 GB**, not 6. |
| RAM | 32 GB | Not the bottleneck |
| `ollama list` | empty | Nothing downloaded yet |
| CPU / disk / OS | i5-13420H 8C/12T, 512 GB NVMe, Windows 11 Home | CPU matters only if the model spills off the GPU |

## Verified on the laptop (2026-12-14, your PowerShell output)

| Check | Result |
|---|---|
| Repo clone | `D:\!Zain\yt_niches`, branch `claude/kind-fermi-mkyyf2` at `6fa5c54`. Python 3.12.10 venv: **47 passed**. |
| Env vars saved (user scope) | `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_NUM_PARALLEL=1`. Backup at `%USERPROFILE%\ollama_env_backup.json` (both were unset before). |
| Env vars active | `server config` at `2026-12-14T20:50:05+05:00`: `OLLAMA_MAX_LOADED_MODELS:1`, `OLLAMA_NUM_PARALLEL:1` |
| GPU after restart | `library=CUDA compute=8.6`, "NVIDIA GeForce RTX 3050 6GB Laptop GPU", `total="6.0 GiB" available="5.0 GiB"`, CUDA libs `cuda_v13` |
| VRAM in use with no model | 748 MiB (nvidia-smi) |
| Template check, `qwen3:4b-instruct-2507-q4_K_M` | **Pass.** No `<think>`, `.Think` or `IsThinkSet`. ChatML plus tool calls. Weights layer 2,497,280,480 bytes. Ollama defaults: `temperature 0.7, top_k 20, top_p 0.8, repeat_penalty 1`, stop on `<|im_start|>` and `<|im_end|>`. |
| Models installed | none |

**Lessons from the restart:**
- **Closing the Ollama window doesn't quit it.** It keeps running in the tray, still on the old settings.
- **What worked:** `Stop-Process -Name "ollama app","ollama"`, then `Start-Process "$env:LOCALAPPDATA\Programs\Ollama\ollama app.exe"` from a PowerShell window opened after the variables were saved.

## Benchmark 4: model groups evidence and drafts titles, code writes reasons (2026-12-14) → REJECT

Raw report: `docs/benchmarks/2026-12-14_qwen3-4b-instruct-2507_hp-victus_v4.json`. 10 trials, prompt `v4-2026-12-14`, commit `fc5e016`, seeds 1001–1010, one retry per trial. Reports 1–3 are unchanged.

| Measure | Result |
|---|---|
| Accepted first try | **0/10.** Every first answer put "24" in title 1, against rule 1 (the fourth benchmark in a row where the number rule was ignored). T2 also copied E1 and E6. |
| Accepted after one retry | 9/10. The retry replaced "24 Hours" with "Early" / "the First Day". |
| Human review | 1/10 (T2: "Mistakes in Winter Car Survival Kits" is still E6's title) |
| Grouping matched the evidence topics | 10/10 on the first try, but code already computes these topics (EVIDENCE_CLUSTER) |
| Invented facts reaching the user | **0.** Every reason and figure was written by code from the evidence. |
| Thinking leaks / cut-offs | 0 / 0 |
| Speed | median **51.4 tok/s**. About 2.5 s per attempt, about 5 s per trial with the retry. |
| VRAM / RAM | peak **4638 MiB** of 6144, 100% GPU. Ollama RAM peak **910 MiB**. |

**All final titles across the 10 trials (manual audit; checker passed every one except "Mistakes in…"):**

| Title (trials) | Verdict | Why |
|---|---|---|
| "Why Most Bug-Out Bags Fall Short Early" (8) and "What Makes Bug Out Bags Fall Short Early" (T2) | Not usable | E1's title with synonyms swapped ("Fail in the First 24 Hours" → "Fall Short Early"). It repeats a competitor's claim ("most bags fail") as if it were fact. It ignores the keyword E4 ("checklist") that the model grouped with it. |
| "What Most Bug-Out Bags Don't Prepare For in the First Day" (T7) | Not usable | The same E1 paraphrase. Bags don't "prepare"; the wording is broken. |
| "Water Filters That Target Viruses in Swamp Water" (7), "…and Virus Removal…" (T3), "…for Virus Removal…" (T5) | Weak; a topic label at best | Flat label with no question and no hook. It misses the real angle in the evidence: viewers asking which filter removes viruses, not just bacteria. Structurally close to E2's title. |
| "Common Errors in Winter Car Survival Kits" (9) | Not usable | E6's title with "Mistakes" → "Errors". The idea itself is weak: E6 is typical for its channel (ratio 1.1), and it is only here because the prompt forces three ideas. |

**Checker misses found in this audit:** copying an evidence title with synonyms swapped ("Fall Short Early", "Common Errors") is not detected, because word-overlap Jaccard is 0.29–0.5 against the 0.8 limit. Removing "kit"/"common" from topic words was checked: it did not let any of these titles through.

**Variety:** 10 seeds gave essentially one set of three titles (temperature 0.2).

**Manual verdict:** 0/10 trials have a title usable as is. The v4 pipeline is *safe*, because nothing false reaches the user, but the model adds almost no value: the grouping duplicates what code already computes, and the titles are reworded competitor titles or flat labels.

## Benchmark 3: prompt v3, code renders all figures (2026-12-14) → REJECT

Raw report: `docs/benchmarks/2026-12-14_qwen3-4b-instruct-2507_hp-victus_v3.json`. 10 trials, prompt `v3-2026-12-14`, commit `41df95e`, seeds 1001–1010. Reports 1 and 2 are unchanged.

| Measure | Result |
|---|---|
| Grounded (checker) | **0/10.** The model wrote a number in **10/10** trials despite rule 1. "within 24 hours" (from E1's title) appears in every angle. T7 and T9 also restate raw figures (6.1, 37, 96k, 1.1). T3 invents "Day 2"; T1 turns "24 hours" into "Day 24". |
| Quality (checker) | 6/10. Failures: E6's title copied (T5, T8, T10), duplicate virus topic (T6), E4 filler + duplicate (T10). |
| Thinking leaks / cut-offs | 0/10 / 0/10 (all `done_reason: stop`) |
| Speed | median **50.2 tok/s** (49.7–50.5). 4.4–5.4 s per warm trial. |
| VRAM / RAM | peak **4640 MiB** of 6144, 100% GPU. Ollama RAM peak **916 MiB** (`llama-server.exe` 813). |
| Prompt size | 710 tokens |

**Better than v2:** the duplicate virus topic dropped from 10/10 to 1/10. E6 filler dropped from 5/10 to 0/10 (E4 filler in 1/10). The copied E5 label dropped from 10/10 to 0/10.

**Manual audit, found in every trial and NOT detectable by the checker:** the angles state invented facts as true. Examples: "fails within 24 hours due to outdated gear choices" (no cause is in the evidence), "water filters marketed for swamp water don't reliably remove viruses" (the evidence is a viewer question, not a finding), "growing demand… rising number of videos" (T10), "low engagement" for a typical 1.1 ratio (T4, T9), and "Why There's No Water Filter That Kills Viruses" (T6, false). Titles add settings that aren't in the evidence ("in the Wild", "Real Use", "Real-World Check", "Runs Out of Supplies").

**Checker errors in this run (none changed a verdict; each affected trial fails on genuine problems too):**
- `gap` claim false positive on "preparation gaps" (T6, T8).
- `duplicate_topic` false positive in T10 on the generic words `common` and `kit`, caused by the E4 filler citation.
- Missed: the "Real-World Check" promise (T7), and the "Day 24" distortion, which was only caught because all numbers are banned.

**Manual verdict:** 0/10 publishable. Across 3 benchmarks and 23 trials, 0 outputs were publishable.

## Benchmark 2: same model, stricter checker and prompt v2 (2026-12-14) → REJECT

Raw report: `docs/benchmarks/2026-12-14_qwen3-4b-instruct-2507_hp-victus_v2.json`. 10 trials, prompt `v2-2026-12-14`, commit `f633361`. Benchmark 1's report is unchanged.

| Measure | Result |
|---|---|
| Fully clean (grounded and quality) | **3/10** (trials 1, 5, 8) |
| Grounded | 5/10. All 5 failures are the same pattern: idea 3 cites only E5 but uses E3's data ("37 similar questions", "comment question"). **No invented facts, quotes or numbers in any trial.** |
| Quality | 7/10. All 3 failures are "Actually" in a title. |
| Thinking leaks / cut-offs | 0/10 / 0/10 |
| Speed | median **50.0 tok/s** (46.0–50.7). About 5 s per trial warm. |
| Load | 2.54 s, against 63 s on the very first load in benchmark 1 (disk was probably cold; not proven) |
| VRAM | peak **4630 MiB** of 6144 (about 1.5 GiB free). 100% GPU, 0 GB spilled. GPU busy at about 97%. |
| RAM (measured during the run) | Ollama total peak **909 MiB**: `llama-server.exe` 807, `ollama.exe` 59, `ollama app.exe` 44 |
| Prompt size | 671 tokens. 8192 context is oversized for this test, but real evidence bundles will be bigger. |

**Missed by the checker (manual audit, every trial):**
1. **Two of three ideas are the same topic** (virus water filtration) in **10/10** trials. `distinct_titles` only compares exact strings.
2. **Irrelevant citation used as padding:** E6 (winter car kit) is cited on the water-purification idea in 5/10 trials, which supplies a figure for rule 3. The "specific figure" rule I added encourages this.
3. **Evidence numbers used meaninglessly:** "Bug Out Bag Checklist Performance After 9 Days" (E1's age) in 5/10 trials. The number is in the evidence, so it passes. It's still a nonsense title, and it misdescribes E1, which isn't a checklist video.
4. **Topic labels as titles:** "Virus-Rated Water Purification for Preppers" is E5's topic copied word for word.
5. **Near-identical output** across trials (temperature 0.2).

**Manual verdict:** 0/10 trials would be publishable without edits. That includes the 3 "clean" ones.

## Benchmark 1: `qwen3:4b-instruct-2507-q4_K_M` (2026-12-14, HP Victus) → REJECT

Raw report: `docs/benchmarks/2026-12-14_qwen3-4b-instruct-2507_hp-victus.json`. 3 trials, `num_ctx` 8192, `num_predict` 1024, temperature 0.2, synthetic evidence.

| Measure | Result | Source |
|---|---|---|
| Download | Weights layer `85e4a5b7b8ef…`, 2.5 GB. Ollama printed "verifying sha256 digest … success". `ollama list` ID `0edcdef34593` is the manifest digest. | pull output |
| Architecture (real values) | 36 layers, 32 heads, **8 KV heads**, key/value length 128, embedding 2560, trained context 262144 | `/api/show` |
| GPU offload | **37/37 layers on GPU**, `gpu_percent` 100, 0 GB in system RAM | server.log, `/api/ps` |
| VRAM breakdown | weights 2375.91 MiB + KV cache 1152.00 MiB (f16, 8192 cells) + compute 180.03 MiB | server.log |
| VRAM, nvidia-smi | 787 MiB idle → **4594 MiB loaded** → 787 MiB after unload. About 1.5 GiB headroom remains. | report |
| Estimate vs measured | KV-cache estimate (about 1.2 GB) matched exactly. Total ran lower than estimated (about 3.6 GiB vs 4.0–4.3 GB). | — |
| Generation speed | **50.0 tokens/s**, steady across all 3 trials | `eval_count/eval_duration` |
| First load | 63 s, and trial 1 took 102 s end to end. Warm trials took 4.7–5.6 s. **Cause of the slow first run not established.** | report |
| Prompt speed | Unreliable. 13.8 tok/s cold, about 9000 tok/s warm: the repeated identical prompt was probably cached. | report |
| System RAM (process) | **Not measured under load.** The monitor ran after the model had unloaded (GPU at 789 MiB), so 102 MB is idle Ollama only. | monitor output |
| Thinking leaks | **0/3** with `think: false` | report |
| Grounding | **1/3 (FAIL).** Trials 1 and 3 put "**7** Essential Items" and "**3** Critical/Common Mistakes" in titles. Neither number is in the evidence, and the prompt forbids numbers that aren't. The checker caught the 7 but **missed the 3**, because `EVIDENCE_NUMBERS` whitelists "3". | report + code review |
| Quality checks | 3/3 passed, but **the checks are too shallow** (length, distinct, banned phrases) to judge usefulness | report |

**Editorial review (manual):**
- **Formula titles:** "You Must Avoid", "Actually Have", "You're Making".
- **An unbacked promise:** "Testing the Truth" promises a test nobody plans to run.
- **Vague reasons:** they never use the evidence numbers ("high outlier ratio", "moderate view count").
- **Weak evidence oversold:** E6's 1.1 ratio is about average, yet it was called a signal.
- **Trials 1 and 3 are nearly identical**, so the failure is systematic, not random.

**Findings that affect the build:**
- **Always send `think: false`.** Ollama lists this model's capabilities as `tools, thinking, completion`, and its template source is `gguf_chat_template` (it contains think tags). At v0.40.22, a request that omits `think` to a thinking-capable model **defaults to thinking** (`server/routes.go`, ChatHandler). The app's Ollama client must send `think: false` every time.
- **Raw output can't go to users.** Every LLM output has to pass the grounding check, and ungrounded output must be rejected or regenerated.

## Verified at Ollama v0.40.22 (source files fetched from the tag, 2026-12-14)

| Fact | Source at `v0.40.22` |
|---|---|
| With less than 23 GiB of VRAM, the default context is **4096** tokens. (24 GB+ cards get 32k, 48 GB+ get 256k.) The server logs this as `vram-based default context`. | `server/routes.go` |
| A context size sent by the app (`num_ctx`) is used as-is. Ollama only shrinks the context by itself after an out-of-memory load when the size came from its own default. | `server/sched.go`, `reduceAutoNumCtxForLoadOOM` |
| `OLLAMA_NUM_PARALLEL` defaults to 0, which means 1 on CUDA. Only Apple's MLX picks a different value. | `envconfig/config.go`, `docs/faq.mdx` |
| `OLLAMA_MAX_LOADED_MODELS` defaults to 3 per GPU | `docs/faq.mdx` |
| Flash Attention is used **automatically** when the backend and device support it. `=1` forces it on, `=0` turns it off. | `docs/faq.mdx` |
| `OLLAMA_KV_CACHE_TYPE`: default `f16`. `q8_0` takes about half the memory. High-GQA models such as Qwen "may see a larger impact on precision". | `docs/faq.mdx` |
| All seven variables from the earlier proposal exist in this version | `envconfig/config.go` |
| `/api/chat` accepts `think` (true/false or a level) and `keep_alive`. It returns `eval_count`, `eval_duration`, `prompt_eval_count`, `prompt_eval_duration` and `load_duration`. `/api/ps` returns `size` and `size_vram`. | `docs/api.md` |
| On CUDA cards with 8 GiB or less, and context above 4096, Ollama uses a smaller batch when Flash Attention is off. That doesn't apply here, because Flash Attention is on automatically. | `server/sched.go` |

## Model: what's verified and what isn't

**Compatibility.** Qwen3 is a model family Ollama supports. The upstream Qwen3 README has an Ollama section. Ollama 0.40.22 runs GGUF models through the upstream `llama-server`, as its own `llm/server.go` says. I can't check the exact `qwen3:4b` registry entry from here: **ollama.com, registry.ollama.ai and huggingface.co are blocked in this session.** So the manifest check below runs on your laptop.

**The tag is the real open question.** The official Qwen3 README (github.com/QwenLM/Qwen3) shows that two 4B versions exist:
- **Qwen3-4B (April 2025)**: one model with both thinking and non-thinking modes.
- **Qwen3-4B-Instruct-2507** (non-thinking only) and **Qwen3-4B-Thinking-2507** (thinking only), released 2025-08-06.

Which of these `qwen3:4b` pointed to was unknown until your registry check (results below).
- **A thinking-only build** would reason even when we send `think: false`. That burns tokens and time.
- **For our job** (structured JSON grounded in evidence), the **non-thinking Instruct-2507** build is the better fit, if Ollama publishes it.

The benchmark now **rejects** any model that reasons despite `think: false`.

**Read-only manifest check (downloads a few KB of JSON, no model weights).** Run it in PowerShell:

```powershell
$reg = "https://registry.ollama.ai/v2/library/qwen3"
$hdr = @{ Accept = "application/vnd.docker.distribution.manifest.v2+json" }
function Get-Json($url, $headers) {
  $raw = (Invoke-WebRequest -Uri $url -Headers $headers -UseBasicParsing).Content
  if ($raw -is [byte[]]) { $raw = [Text.Encoding]::UTF8.GetString($raw) }
  $raw | ConvertFrom-Json
}
foreach ($t in "4b", "4b-q4_K_M", "4b-instruct-2507-q4_K_M", "4b-thinking-2507-q4_K_M") {
  try {
    $m = Get-Json "$reg/manifests/$t" $hdr
    $w = $m.layers | Where-Object { $_.mediaType -eq "application/vnd.ollama.image.model" }
    $info = ""
    if ($m.config.size -lt 102400) {   # only fetch the config if it's tiny; the weights blob is never requested
      $c = Get-Json "$reg/blobs/$($m.config.digest)" @{}
      $info = "quant={0} size_class={1} family={2}" -f $c.file_type, $c.model_type, $c.model_family
    }
    "{0,-26} weights={1:N2} GB  {2}  weights_id={3}" -f $t, ($w.size / 1GB), $info, $w.digest.Substring(7, 12)
  } catch { "{0,-26} not available: {1}" -f $t, $_.Exception.Message }
}
```

How to read it:
- **Matching `weights_id`s mean the same weights.** If `4b`'s weights_id equals `4b-instruct-2507-q4_K_M`'s, then `qwen3:4b` is the Instruct-2507 build.
- **Untested.** I couldn't run this script, because the registry is blocked here.
- **If it errors,** open https://ollama.com/library/qwen3/tags in your browser instead. Send me the rows for the 4b tags: name, size and the short hash.
- **No hidden download.** The script asks only for manifests and config blobs under 100 KB. It never requests the weights layer.

**Registry results (you ran the check, 2026-12-14):**

| Tag | Weights | Quantization | Weights ID |
|---|---|---|---|
| `qwen3:4b` | 2.33 GB | Q4_K_M | **same as thinking-2507** |
| `qwen3:4b-thinking-2507-q4_K_M` | 2.33 GB | Q4_K_M | (same as above) |
| `qwen3:4b-instruct-2507-q4_K_M` | 2.33 GB | Q4_K_M | different |
| `qwen3:4b-q4_K_M` | 2.44 GB | Q4_K_M | different (the original April 2025 hybrid, by elimination) |

**What this means:**
- **Plain `qwen3:4b` is the thinking-only build.** That matches Qwen's own warning: "Ollama's naming may not be consistent with the Qwen's original naming … `qwen3:30b-a3b` in Ollama points to `qwen3:30b-a3b-thinking-2507-q4_K_M`" (QwenLM/Qwen3 README).
- **Qwen says the thinking build can't be switched off:** "Qwen3-Thinking-2507 supports only thinking mode … the default chat template automatically includes `<think>`".
- **So plain `qwen3:4b` is rejected for this project.** It would think on every request.

**Decision: `qwen3:4b-instruct-2507-q4_K_M`.** The evidence:

| Claim | Source | Status |
|---|---|---|
| Non-thinking: "Qwen3-Instruct-2507 supports only non-thinking mode and does not generate `<think></think>` blocks in its output" | QwenLM/Qwen3 README (official), Qwen3-Instruct-2507 section | Verified. The note covers the Instruct-2507 line, and the README lists 4B in it. |
| Qwen3-4B-Instruct-2507 is an official release (2025-08-06) | Same README, news section | Verified |
| Better at "instruction following … tool usage" than the old non-thinking mode | Same README | Qwen's own claim, not independently tested. The benchmark tests it on our task. |
| Ollama 0.40.22 accepts `think: false` for a model without thinking; only `think: true` is refused | `server/routes.go` ChatHandler at tag v0.40.22 | Verified |
| `format` with a JSON schema constrains the output | `server/routes.go` `prepareStructuredOutput` at v0.40.22, plus `docs/api.md` | Verified in source. Real output gets measured by the benchmark. |
| The Hugging Face model card (sampling defaults, context) | huggingface.co | **Not checked:** blocked here |
| Ollama's template and default parameters for this tag | registry template and params layers | **Not checked from here.** You run the read-only check below. |

**Template check (read-only, under 100 KB, never the weights):**

```powershell
$reg = "https://registry.ollama.ai/v2/library/qwen3"
$hdr = @{ Accept = "application/vnd.docker.distribution.manifest.v2+json" }
function Get-Text($url, $headers) {
  $raw = (Invoke-WebRequest -Uri $url -Headers $headers -UseBasicParsing).Content
  if ($raw -is [byte[]]) { $raw = [Text.Encoding]::UTF8.GetString($raw) }
  $raw
}
$m = Get-Text "$reg/manifests/4b-instruct-2507-q4_K_M" $hdr | ConvertFrom-Json
$m.layers | Select-Object mediaType, size | Format-Table -AutoSize
foreach ($l in $m.layers | Where-Object { $_.mediaType -match "template|params|system" }) {
  if ($l.size -lt 102400) { "==== $($l.mediaType)"; Get-Text "$reg/blobs/$($l.digest)" @{} }
}
```

**What to look for:**
- **Template:** it should contain **no** `<think>` tag and no `IsThinkSet` or `Think` branch.
- **Params:** the default temperature, top_p, top_k and stop tokens.
- **No template layer?** Then the template is built into Ollama's Qwen3 renderer. After the download, `ollama show <tag>` and the benchmark's `identity.capabilities` and `identity.template_has_think_tags` show it.
- **What decides it:** whatever the template says, `thinking_leak_runs` = 0 across all trials.

## Memory estimate for 4B at 8k context (ESTIMATES; the benchmark replaces them with measurements)

| Part | Estimate | Basis |
|---|---|---|
| Weights, Q4_K_M | **2.33 GB (measured from the registry manifest)** | Your Step 1 check |
| KV cache, 8192 tokens, f16 | about 1.2 GB | 2 × layers × KV heads × head size × 2 bytes × 8192. I **assumed** Qwen3-4B has 36 layers, 8 KV heads and a head size of 128. I couldn't fetch its config, and the benchmark now reads the real values from `ollama show`. |
| KV cache, 8192 tokens, q8_0 | about 0.65 GB | About half of f16 (`docs/faq.mdx`) |
| Compute buffers and CUDA runtime | about 0.5–0.8 GB | Rough. Varies with batch size and driver. |
| **Total, default f16 cache** | **about 4.0–4.3 GB** | Fits in the 5 GB you have free, **with little margin** |
| **Total, q8_0 cache** | about 3.7–4.0 GB | Fallback only, if the benchmark shows a spill |
| System RAM | about 1–3 GB | Runner process plus the memory-mapped model file. Small next to 32 GB. Any part that doesn't fit on the GPU (`size − size_vram`) moves into RAM, and the benchmark reports it. |

**Bottom line:** at 8k, the 4B model should fit fully on the GPU with the **default** cache type, but only just. Your 5 GB of free VRAM is the hard limit.

**If the benchmark shows less than 100% on the GPU,** fix it in this order:
1. **Check the real prompt size** (`prompt_tokens` in the report). If evidence bundles fit in about 3k tokens, use `num_ctx` 4096. That costs no quality.
2. **Otherwise use a `q8_0` cache.** It costs a little precision, and the Ollama FAQ warns about this for Qwen.

## Recommended Ollama settings (revised after checking v0.40.22)

The earlier plan had seven variables. Checked against this version's source, **five of them are unnecessary or counterproductive:**

| Variable | Earlier | Now | Why |
|---|---|---|---|
| `OLLAMA_CONTEXT_LENGTH` | 8192 | **drop** | The app sends `num_ctx` with every request, so a global value adds nothing. It would also stop Ollama from shrinking context by itself after an out-of-memory error for **every** tool on your laptop. |
| `OLLAMA_FLASH_ATTENTION` | 1 | **drop** | Already on automatically for supported GPUs. Check `flash_attn` in `server.log` after the first load. |
| `OLLAMA_KV_CACHE_TYPE` | q8_0 | **drop for now** | The default f16 cache should fit (see above). Quantizing it costs Qwen precision. Use it only if the benchmark proves we need it. |
| `OLLAMA_KEEP_ALIVE` | 5m | **drop** | 5m is already the default, and the app sends `keep_alive` with every request |
| `OLLAMA_MAX_QUEUE` | 16 | **drop** | The app never queues more than 1 request. Low value. |
| `OLLAMA_MAX_LOADED_MODELS` | 1 | **keep (optional)** | The default is 3 per GPU. Two models can't share 5 GB. |
| `OLLAMA_NUM_PARALLEL` | 1 | **keep (optional)** | Already 1 on CUDA. Setting it keeps it at 1 if a future update changes the default. |

**The benchmark needs no environment variables at all.** It sends `num_ctx`, `think` and `keep_alive` itself, loads one model and unloads it. So the order is:
1. Manifest check
2. Download (after you approve)
3. Benchmark
4. Only then, if you want them, the two optional variables

## Steps

### Step 0: Baseline (read-only)

```powershell
ollama --version
nvidia-smi --query-gpu=name,memory.used,memory.total,driver_version --format=csv
ollama list
# Existing OLLAMA_* variables, user and machine level (blank = not set)
foreach ($n in "OLLAMA_MAX_LOADED_MODELS","OLLAMA_NUM_PARALLEL","OLLAMA_CONTEXT_LENGTH","OLLAMA_KV_CACHE_TYPE","OLLAMA_FLASH_ATTENTION") {
  "{0} user='{1}' machine='{2}'" -f $n, [Environment]::GetEnvironmentVariable($n,"User"), [Environment]::GetEnvironmentVariable($n,"Machine") }
# What the server decided at startup
Select-String -Path "$env:LOCALAPPDATA\Ollama\server.log" -Pattern "inference compute","vram-based default context" | Select-Object -Last 4
```

Expect `default_num_ctx=4096` in the last line. If any `machine=` value is set, tell me before going on.

### Step 1: Manifest check (read-only, a few KB)

Run the script from "Model: what's verified and what isn't" above and paste the output.

### Step 2: Download one model (needs your approval; about 2.5 GB)

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama list                                   # this ID is the MANIFEST digest, not the weights. Verify the weights with the check below.
ollama show qwen3:4b-instruct-2507-q4_K_M     # architecture, parameters, quantization, context length, capabilities
```

Weights check: the local manifest must name the same weights digest as the registry, and the file on disk must have that exact size. Models live in `C:\Users\%username%\.ollama\models` (`docs/faq.mdx`).

```powershell
$man = Get-Content "$HOME\.ollama\models\manifests\registry.ollama.ai\library\qwen3\4b-instruct-2507-q4_K_M" -Raw | ConvertFrom-Json
$w = $man.layers | Where-Object { $_.mediaType -eq "application/vnd.ollama.image.model" }
"local weights digest: $($w.digest)  size: $($w.size)"
$blob = "$HOME\.ollama\models\blobs\" + ($w.digest -replace ':', '-')
"file on disk: $((Get-Item $blob).Length) bytes"
"sha256 of file: sha256:$((Get-FileHash $blob -Algorithm SHA256).Hash.ToLower())"   # takes about 30 s
```

Expected: size `2497280480`, and the file's SHA-256 equals the weights digest. During `ollama pull`, the line for the 2.5 GB layer shows the first 12 characters of that digest, the same `weights_id` as in the registry check.

To remove it later: `ollama rm qwen3:4b-instruct-2507-q4_K_M`. Don't pull plain `qwen3:4b`: it's the thinking build.

### Step 3: Benchmark (writes only the report file)

Plug in the charger and close games, video and other GPU apps. Then:

```powershell
cd $HOME\yt_niches
git pull
.\.venv\Scripts\python.exe scripts\benchmark_llm.py --models qwen3:4b-instruct-2507-q4_K_M --num-ctx 8192 --num-predict 1024 --trials 3 --out llm_benchmark_4b.json
```

In a **second** PowerShell window, while trial 2 or 3 is running:

```powershell
ollama ps
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu --format=csv
Get-Process | Where-Object { $_.ProcessName -like "*ollama*" -or $_.ProcessName -like "*llama*" } | Select-Object ProcessName, @{n="RAM_MB";e={[int]($_.WorkingSet64/1MB)}}
```

After it finishes:

```powershell
Select-String -Path "$env:LOCALAPPDATA\Ollama\server.log" -Pattern "offload","layers","flash_attn","KV","kv cache","CUDA0" | Select-Object -Last 25
```

Those log patterns are a best guess at llama-server's wording. Paste whatever matches.

What each requirement maps to:

| You asked for | Where it is |
|---|---|
| GPU offload | `memory_fit.gpu_percent`, the `ollama ps` PROCESSOR column, and the "offloaded N/N layers" log line |
| VRAM use | `memory_fit.size_vram_gb`, plus nvidia-smi before, during and after |
| System RAM use | `memory_fit.size_system_ram_gb` and the `Get-Process` RAM_MB column |
| Speed | `median_tokens_per_s` (generation), `prompt_tokens_per_s`, `load_s` |
| Output quality | `quality` per run, plus the full `response` text for your own review |
| Evidence grounding | `score.grounded`: valid JSON, only real evidence IDs, no invented numbers |
| Right weights | `identity`: digest, quantization, layers, KV heads, context length, thinking tags |
| Thinking leak | `thinking_leak_runs` must be 0 |
| Runaway output | `num_predict` 1024 caps it (the Qwen README warns about unlimited generation in Ollama). `done_reason` = `length` means it was cut off. |

The benchmark only calls `/api/tags`, `/api/show`, `/api/chat` and `/api/ps`, all checked by a test. It never pulls or deletes a model, and it unloads the model at the end. Its evidence is synthetic: it tests the model's behaviour, not real YouTube data.

**Verdict rules:**
- **REJECT** if any trial is ungrounded, fails the quality checks, reasons despite `think: false`, or runs under 10 tokens/s.
- **USABLE WITH CAUTION** if part of the model sits off the GPU.
- **PASS** only when it's grounded, clean, fast enough and 100% on the GPU.

### Step 4 (optional; any time, before or after the benchmark): pin the two variables

Back up, then apply. User scope only; no admin needed.

```powershell
cd $HOME\yt_niches
$names = "OLLAMA_MAX_LOADED_MODELS","OLLAMA_NUM_PARALLEL"
$b = @{}; foreach ($n in $names) { $b[$n] = [Environment]::GetEnvironmentVariable($n,"User") }
$b | ConvertTo-Json | Set-Content -Encoding UTF8 ollama_env_backup.json
# Quit Ollama from the tray icon first. It reads these variables only at startup.
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_LOADED_MODELS", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_NUM_PARALLEL", "1", "User")
foreach ($n in $names) { "{0} = {1}" -f $n, [Environment]::GetEnvironmentVariable($n,"User") }
```

Start Ollama again from the Start menu, then open a new PowerShell window.

**Check that Ollama actually uses them.** At startup it logs its effective settings as `msg="server config" env="map[...]"` (`server/routes.go`, v0.40.22):

```powershell
Select-String -Path "$env:LOCALAPPDATA\Ollama\server.log" -Pattern '"server config"' | Select-Object -Last 1 |
  ForEach-Object { [regex]::Matches($_.Line, 'OLLAMA_(MAX_LOADED_MODELS|NUM_PARALLEL):\S*') | ForEach-Object Value }
```

Expected output: `OLLAMA_MAX_LOADED_MODELS:1` and `OLLAMA_NUM_PARALLEL:1`. A `0` means Ollama started before the change or from an old window. Quit it from the tray and start it again.

**Rollback** (quit Ollama first):

```powershell
cd $HOME\yt_niches
(Get-Content ollama_env_backup.json -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { [Environment]::SetEnvironmentVariable($_.Name, $_.Value, "User") }
```

A value that was blank before is deleted again.

### When qwen3:8b would be proposed

Only if 4B shows a genuine need:
- it fails grounding in any trial
- it fails the quality checks repeatedly
- you review its output and find it too shallow

Speed alone isn't a reason. With about 5 GB of weights against your 5 GB of free VRAM, 8B **will** spill into system RAM and run slower. Any 8B proposal comes back to you first, with its measured size.

## Part A: Install Ollama on Windows 11 (DONE by you, 2026-12-14; kept for reference)

**Scope of this part:**
- **Does:** installs the Ollama app, and confirms that Ollama starts and detects the RTX 3050.
- **Doesn't:** apply the environment variables in the next section, download Qwen or any other model, or change any other Windows setting.

When you're done, send me the output of **A5** and wait for my reply before anything else.

**Sources:** github.com/ollama/ollama, all fetched 2026-12-14:
- `README.md`: download links
- `docs/windows.mdx`: requirements, locations, uninstall
- `docs/troubleshooting.mdx`
- `discover/types.go`: the GPU-detection log line

### A1. Check requirements (read-only)

| Requirement (Ollama `docs/windows.mdx`) | Your laptop |
|---|---|
| Windows 10 22H2 or newer, Home or Pro | Windows 11 Home 64-bit ✅ |
| "NVIDIA 551.61 or newer Drivers if you have an NVIDIA card" (`docs/gpu.mdx` says 550+) | 621.24 ✅ |
| "at least 4GB of space for the binary install", plus space for models | 512 GB NVMe. Check free space below. |
| No Administrator rights needed. Installs into your home directory by default. | — |

```powershell
# Free space on C: in GB (read-only)
[math]::Round((Get-PSDrive C).Free / 1GB, 1)

# Confirms Windows can see the NVIDIA GPU and driver (nvidia-smi is installed with the driver)
nvidia-smi
```

If `nvidia-smi` isn't recognised or shows no GPU, stop and send me the output. Ollama won't see the GPU either.

### A2. Download from the official source

Official Windows installer, linked from Ollama's own README:

**https://ollama.com/download/OllamaSetup.exe**

The README also offers a one-line install, `irm https://ollama.com/install.ps1 | iex`. **I recommend the `.exe` instead.** The one-liner runs a remote script directly. With the `.exe` you can check the file before running it, and you see every installer screen.

After downloading, check the file's digital signature (read-only):

```powershell
Get-AuthenticodeSignature "$HOME\Downloads\OllamaSetup.exe" | Format-List Status, StatusMessage, SignerCertificate
```

`Status` should be **Valid**. Send me the signer name shown in `SignerCertificate`. I couldn't confirm the expected publisher name from here, so we'll check it rather than assume it. If Status is anything other than Valid, don't run the installer.

### A3. Install with the recommended options

1. Double-click `OllamaSetup.exe` and click **Install**.
   - Don't run it "as administrator"; it isn't needed.
   - Keep the **default location**, which is your user folder on C:. Your laptop has one SSD, so there's no reason to change it.
   - Don't use `/DIR=` or `OLLAMA_MODELS`, which move the install or models elsewhere.
2. When it finishes, Ollama starts in the background and a llama icon appears in the system tray (bottom right, possibly under the ^ arrow).
3. Ollama may open its own app window offering to chat or download a model. **Don't pick a model and don't send a chat message**: sending one would download a model. Just close the window. Ollama keeps running in the tray.

The installer adds `%LOCALAPPDATA%\Programs\Ollama` to your user PATH. **Open a new PowerShell window** after installing so it picks this up.

### A4. Where Ollama puts files (for reference)

| Folder | Contents |
|---|---|
| `%LOCALAPPDATA%\Programs\Ollama` | Program files (added to your user PATH) |
| `%LOCALAPPDATA%\Ollama` | Logs: `server.log` (latest), `server-#.log` (older), `app.log`, `upgrade.log` |
| `%HOMEPATH%\.ollama` | Models and configuration. Should stay empty for now. |
| `%TEMP%\ollama*` | Temporary files |

**Uninstall:** Windows Settings → Apps → Installed apps (Add or remove programs) → Ollama → Uninstall.

### A5. Verify everything (read-only; downloads nothing)

Run this whole block in a **new** PowerShell window and send me the full output:

```powershell
"--- 1. ollama command and version"
Get-Command ollama | Select-Object -ExpandProperty Source
ollama --version

"--- 2. Ollama processes running"
Get-Process | Where-Object { $_.ProcessName -like "ollama*" } | Select-Object ProcessName, Id

"--- 3. Local API answers (127.0.0.1 only)"
Invoke-RestMethod http://127.0.0.1:11434/api/version

"--- 4. Installed models (should be empty)"
ollama list

"--- 5. GPU detection lines from the server log"
Select-String -Path "$env:LOCALAPPDATA\Ollama\server*.log" -Pattern "inference compute" | Select-Object -Last 3 | ForEach-Object { $_.Line }

"--- 6. GPU as the driver sees it"
nvidia-smi --query-gpu=name,memory.used,memory.total,driver_version --format=csv

"--- 7. Our variables are still NOT set (expected blank)"
foreach ($n in "OLLAMA_CONTEXT_LENGTH","OLLAMA_NUM_PARALLEL","OLLAMA_MAX_LOADED_MODELS","OLLAMA_FLASH_ATTENTION","OLLAMA_KV_CACHE_TYPE","OLLAMA_KEEP_ALIVE","OLLAMA_MAX_QUEUE") { "{0} = '{1}'" -f $n, [Environment]::GetEnvironmentVariable($n,"User") }
```

### A6. Reading the GPU-detection result

At startup, Ollama's server writes an `inference compute` log line for each GPU it can use. The fields come from Ollama's source (`discover/types.go`):

```
level=INFO msg="inference compute" id=... library=... compute=... name=... description=... driver=... type=... total=... available=...
```

| Field | What we want to see for your laptop |
|---|---|
| `library` | CUDA (NVIDIA) |
| `compute` | 8.6 (RTX 3050 per Ollama's `docs/gpu.mdx`) |
| `description` / `name` | Mentions the GeForce RTX 3050 Laptop GPU |
| `type` | `discrete` |
| `total` | About 6 GiB. Slightly under 6 is normal. |
| `available` | Free VRAM right now. Lower if games or the browser are using the GPU. |

**GPU not detected** looks like: `id=cpu library=cpu name=cpu`. Ollama only writes that line when it found no usable GPU.

This check needs **no model**. The real proof of GPU offload (`ollama ps` showing `100% GPU`) comes later, after you approve the `qwen3:4b-instruct-2507-q4_K_M` download.

### A7. Troubleshooting if the GPU isn't detected

Work down the list and stop at the first fix that works. Steps marked ⚠️ change something on your laptop, so do them only if you choose to and tell me.

1. **Does Windows see the GPU?** Run `nvidia-smi`. If it errors or lists no GPU, the driver is the problem, not Ollama. Send me the output.
2. **Plug in the charger** and turn off Battery Saver (Settings → System → Power & battery). Laptops can limit or power down the discrete GPU on battery. *This is general laptop behaviour, not from Ollama's docs.*
3. **Restart Ollama cleanly:** right-click the tray icon → **Quit Ollama**, then start **Ollama** from the Start menu. Re-run A5 section 5.
4. **Restart Windows**, then re-run A5. Ollama's troubleshooting guide lists rebooting as a step for GPU initialisation problems.
5. **Collect more detail (temporary, current window only).** This is Ollama's documented debug mode. It doesn't persist and isn't one of our proposed variables. Quit Ollama from the tray, then:
   ```powershell
   $env:OLLAMA_DEBUG = "1"
   & "$env:LOCALAPPDATA\Programs\Ollama\ollama app.exe"
   ```
   Wait 20 seconds, then send me the last 60 lines of the log:
   ```powershell
   Get-Content "$env:LOCALAPPDATA\Ollama\server.log" -Tail 60
   ```
   Closing that PowerShell window ends the debug setting. Quit and restart Ollama from the Start menu to return to normal.
6. ⚠️ **Update the NVIDIA driver** from nvidia.com, or through HP Support Assistant. Ollama's guide says "running the latest driver will yield the best results". Your 621.24 already meets the minimum, so only do this if steps 1–5 point at the driver.
7. ⚠️ **Windows Graphics setting.** Settings → System → Display → Graphics: set `ollama.exe` and `ollama app.exe` to "High performance". *Unverified:* Ollama uses CUDA directly, and this setting mainly affects DirectX apps. Try it only after 1–6, and tell me if it changed anything.

Don't try other fixes from forums or videos without checking with me first. Several of them involve system-wide changes.

### A8. After installation: stop and report

Send me:
1. the full output of **A5**
2. the signer name from **A2**

I'll check the GPU-detection line. Only after that, and with your approval, we move on to:
1. applying the environment variables (Step 0 onward, below)
2. downloading `qwen3:4b-instruct-2507-q4_K_M` (plain `qwen3:4b` turned out to be the thinking-only build)
3. running the benchmark

## App-side settings (already in the code, override in `.env`)

| Setting | Default | Reason |
|---|---|---|
| `YTI_LLM_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` | Chosen from the registry check. Provisional until the benchmark passes. |
| `YTI_LLM_MAX_CONCURRENCY` | `1` | The app never sends parallel LLM requests (validated at most 2) |
| `YTI_LLM_NUM_CTX` | `8192` | Sent with every request. Drop to 4096 if real prompts fit and the model spills. |
| `YTI_LLM_KEEP_ALIVE` | `5m` | Releases VRAM between report runs |
| `YTI_ANALYSIS_WORKERS` | `4` | scikit-learn jobs. Leaves 8 threads for Windows, Ollama and the browser. |
| `YTI_SQLITE_CACHE_MIB` | `64` | SQLite page cache. Tiny next to 32 GB, plenty for this data size. |

SQLite runs with WAL, `synchronous=NORMAL`, a 5 s busy timeout and in-memory temp tables:
- **WAL + NORMAL** stays safe if the app crashes. Only a power loss can lose the last commit, and daily backups cover that.
- **The busy timeout** stops the dashboard and the scheduled job from colliding.

**Background jobs:**
- **API collection** is limited by quota, not CPU. It stays sequential, so there's no gain from more threads.
- **The LLM step** runs last in the daily pipeline and alone (concurrency 1), so it never competes with collection.
- **Task Scheduler** already uses `-MultipleInstances IgnoreNew`. Its default task priority is below normal, so research shouldn't slow down foreground work. That's from my knowledge of Windows, not checked: learn.microsoft.com is blocked here. Check it in Task Scheduler after registering.

## Not yet verified on this laptop

- Actual VRAM use, speed and grounding of either model. That's what the benchmark is for.
- What uses the missing 1 GB of VRAM at startup (display, driver reservation or another app). nvidia-smi in Step 0 shows it.
- The Instruct-2507 tag's Ollama template and default parameters (template check above), and its real layer and KV-head counts (`identity` in the report).
- The Task Scheduler scripts in general. They haven't been run on Windows yet.
