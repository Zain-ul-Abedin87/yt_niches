# Local AI setup: HP Victus 15-fa1xxx (PROPOSED, not applied)

**Status:** proposal only. Nothing has been downloaded or changed on the laptop. Every step below needs your approval and is run by you.

## Hardware profile (as provided by you, 2026-12-14)

| Part | Spec | What it means for this project |
|---|---|---|
| CPU | Intel Core i5-13420H, 8 cores / 12 threads | Plenty for API collection (quota-bound, not CPU-bound). Analysis capped at 4 workers. |
| RAM | 32 GB DDR4-3200 | Room for a model that partly spills out of VRAM, plus SQLite, browser and dashboard |
| GPU | RTX 3050 Laptop, **6 GB VRAM** | The hard limit. Decides model size and context length. |
| Driver | 621.24 | Meets Ollama's requirement |
| Storage | 512 GB NVMe | A 4B model is a few GB. Keep at most 2 models installed. |
| OS | Windows 11 Home 64-bit | Task Scheduler and the Ollama Windows app |

Verified from Ollama's official repository (github.com/ollama/ollama, `docs/gpu.mdx`, `docs/faq.mdx`, `envconfig/config.go`, fetched 2026-12-14):

| Fact | Source |
|---|---|
| RTX 3050 is compute capability 8.6 and supported. NVIDIA needs driver 550 or newer. | `docs/gpu.mdx` |
| `OLLAMA_NUM_PARALLEL` defaults to 1 on non-Metal backends | `docs/faq.mdx` |
| Default context window is 4096 tokens. `OLLAMA_CONTEXT_LENGTH` overrides it. | `docs/faq.mdx` |
| `OLLAMA_KV_CACHE_TYPE=q8_0` uses about half the memory of f16. Qwen-family models (high GQA) can lose more precision with cache quantization, so `q4_0` is not proposed. | `docs/faq.mdx` |
| Flash Attention is used automatically when supported. `OLLAMA_FLASH_ATTENTION=1` forces it. | `docs/faq.mdx` |
| `ollama ps` PROCESSOR column shows `100% GPU` or a CPU/GPU split | `docs/faq.mdx` |

## Model plan

| Order | Model | Why | Expected fit on 6 GB (estimate, must be measured) |
|---|---|---|---|
| 1 | `qwen3:4b` | Small and multilingual (EN/DE/FR/NL matter for Module 08). Has a non-thinking mode, which we use for speed. | Weights about 2.5 GB at 4-bit, plus cache. Should be **100% GPU** at 8k context. |
| 2 | `qwen3:8b` | Evaluate only. Recommend it only if it beats 4B on grounding and stays fast enough. | Weights about 5 GB at 4-bit. With cache and overhead, it **likely spills partly to CPU** at 8k context, so it'll be slower. |

The size figures are my arithmetic (parameters × about 4.9 bits ÷ 8). I couldn't check them: ollama.com and Hugging Face are blocked in this environment. `scripts/benchmark_llm.py` measures the real numbers on your laptop. Newer small models may exist by now. If you want one evaluated, name it and it's just another entry in `--models`.

**Decision rule** (in the benchmark script):
- **Reject** a model unless it's grounded in every trial: valid JSON, only real evidence IDs, no invented numbers.
- **Reject** if median speed is under 10 tokens/s.
- **PASS** only when it's 100% on the GPU.
- **Usable with caution** when it's partly on CPU.

8B becomes the default only if it passes **and** beats 4B on grounding. Speed alone doesn't count.

## Proposed Ollama settings (user environment variables)

| Variable | Value | Why |
|---|---|---|
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Evidence bundles need more than the 4k default. More than 8k costs VRAM. |
| `OLLAMA_NUM_PARALLEL` | `1` | One request at a time. Each extra parallel slot multiplies cache memory. |
| `OLLAMA_MAX_LOADED_MODELS` | `1` | Never two models in 6 GB. The default allows 3 per GPU. |
| `OLLAMA_FLASH_ATTENTION` | `1` | Lower memory as context grows. Needed for cache quantization. |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | About half the cache memory of f16, with small quality loss |
| `OLLAMA_KEEP_ALIVE` | `5m` | Frees VRAM 5 minutes after the last request, so the desktop and games get it back |
| `OLLAMA_MAX_QUEUE` | `16` | The app never needs 512 queued requests. A runaway loop fails fast. |

**How to apply (after approval).** Per Ollama's Windows FAQ:
1. Quit Ollama from the taskbar.
2. Open Settings → search "environment variables" → **Edit environment variables for your account**.
3. Add the variables above.
4. Start Ollama again.

Or, in PowerShell (user scope, no admin needed):

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_CONTEXT_LENGTH", "8192", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_NUM_PARALLEL", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_LOADED_MODELS", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KV_CACHE_TYPE", "q8_0", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "5m", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_QUEUE", "16", "User")
```

To undo, set each value to `$null` with the same command.

**Model download (after approval, about 2.5 GB, then about 5 GB for 8B):**

```powershell
ollama pull qwen3:4b
ollama pull qwen3:8b      # only for the evaluation; remove with `ollama rm qwen3:8b` if it fails
```

**Evaluate:**

```powershell
.\.venv\Scripts\python.exe scripts\benchmark_llm.py --out llm_benchmark.json
ollama ps                 # while a model is loaded: check the PROCESSOR column
```

Paste `llm_benchmark.json` back for review. Plug the laptop in and use a performance power mode while benchmarking. On battery, NVIDIA laptop GPUs run at lower power and the numbers would understate the machine.

## App-side settings (already in the code, override in `.env`)

| Setting | Default | Reason |
|---|---|---|
| `YTI_LLM_MODEL` | `qwen3:4b` | Provisional until the benchmark passes |
| `YTI_LLM_MAX_CONCURRENCY` | `1` | The app never sends parallel LLM requests (validated at most 2) |
| `YTI_LLM_NUM_CTX` | `8192` | Matches the Ollama setting |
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
- Whether Windows reserves part of the 6 GB for the display. On hybrid-graphics laptops the Intel iGPU often drives the screen, leaving the RTX 3050 mostly free. `ollama ps` and `nvidia-smi` will show it.
- The Task Scheduler scripts in general. They haven't been run on Windows yet.
