# Local AI setup: HP Victus 15-fa1xxx (PROPOSED, not applied)

**Status:** configuration approved for documentation and local testing (2026-12-14), `qwen3:4b` only. Nothing has been downloaded or changed on the laptop yet. You run every command yourself.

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
| 2 | `qwen3:8b` | **Not approved for download.** Considered only if 4B shows a genuine need (see below). | Weights about 5 GB at 4-bit. With cache and overhead, it **likely spills partly to CPU** at 8k context, so it'll be slower. |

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

Your approval (2026-12-14) covers documentation and local testing, under these conditions:
- `qwen3:4b` only. **No `qwen3:8b` download.**
- Commands are shown first. The model downloads only after you approve these commands.
- No other Windows settings changed and no other software installed.

The steps below are numbered. Steps 0–1 are read-only. Steps 2–4 change only the seven `OLLAMA_*` variables for **your user account**: no admin, no system-wide settings, no registry edits beyond what `SetEnvironmentVariable` does for user variables. Step 5 downloads about 2.5 GB.

### Step 0: Read-only checks (changes nothing)

```powershell
# Is Ollama installed? If this errors, STOP: installing Ollama is a separate approval.
ollama --version

# GPU and driver as Windows sees them (nvidia-smi ships with the NVIDIA driver)
nvidia-smi --query-gpu=name,memory.used,memory.total,driver_version --format=csv

# Current values of the variables we would set (blank = not set)
$names = "OLLAMA_CONTEXT_LENGTH","OLLAMA_NUM_PARALLEL","OLLAMA_MAX_LOADED_MODELS","OLLAMA_FLASH_ATTENTION","OLLAMA_KV_CACHE_TYPE","OLLAMA_KEEP_ALIVE","OLLAMA_MAX_QUEUE"
foreach ($n in $names) { "{0} = user:'{1}' machine:'{2}'" -f $n, [Environment]::GetEnvironmentVariable($n,"User"), [Environment]::GetEnvironmentVariable($n,"Machine") }

# Models already installed (nothing is downloaded)
ollama list
```

Send me the output if anything looks unexpected. In particular, if any `machine:` value is set: a machine-level value may override or conflict, and I won't propose touching machine settings.

### Step 1: Back up current values (writes one small file)

```powershell
cd $HOME\yt_niches
$names = "OLLAMA_CONTEXT_LENGTH","OLLAMA_NUM_PARALLEL","OLLAMA_MAX_LOADED_MODELS","OLLAMA_FLASH_ATTENTION","OLLAMA_KV_CACHE_TYPE","OLLAMA_KEEP_ALIVE","OLLAMA_MAX_QUEUE"
$backup = @{}; foreach ($n in $names) { $backup[$n] = [Environment]::GetEnvironmentVariable($n,"User") }
$backup | ConvertTo-Json | Set-Content -Encoding UTF8 ollama_env_backup.json
Get-Content ollama_env_backup.json
```

### Step 2: Quit Ollama

Right-click the Ollama icon in the taskbar tray and choose **Quit**. Ollama reads these variables only when it starts (Ollama Windows FAQ).

### Step 3: Apply (user scope only)

```powershell
[Environment]::SetEnvironmentVariable("OLLAMA_CONTEXT_LENGTH", "8192", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_NUM_PARALLEL", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_LOADED_MODELS", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_FLASH_ATTENTION", "1", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KV_CACHE_TYPE", "q8_0", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_KEEP_ALIVE", "5m", "User")
[Environment]::SetEnvironmentVariable("OLLAMA_MAX_QUEUE", "16", "User")
```

### Step 4: Verify, then start Ollama again

```powershell
foreach ($n in "OLLAMA_CONTEXT_LENGTH","OLLAMA_NUM_PARALLEL","OLLAMA_MAX_LOADED_MODELS","OLLAMA_FLASH_ATTENTION","OLLAMA_KV_CACHE_TYPE","OLLAMA_KEEP_ALIVE","OLLAMA_MAX_QUEUE") { "{0} = {1}" -f $n, [Environment]::GetEnvironmentVariable($n,"User") }
```

Then start Ollama from the Start menu. Open a **new** PowerShell window afterwards, because already-open windows keep the old environment.

### Rollback (restores exactly what Step 1 saved)

Quit Ollama first, then:

```powershell
cd $HOME\yt_niches
$backup = Get-Content ollama_env_backup.json -Raw | ConvertFrom-Json
foreach ($p in $backup.PSObject.Properties) { [Environment]::SetEnvironmentVariable($p.Name, $p.Value, "User") }
```

Values that were blank before are removed again (`$null` deletes a user variable).

### Step 5: Download qwen3:4b only (needs your separate go-ahead; about 2.5 GB, estimate)

```powershell
ollama pull qwen3:4b
ollama show qwen3:4b        # confirms parameters, quantization and context length
```

To remove it later: `ollama rm qwen3:4b`.

### Step 6: Benchmark (read-only apart from writing the report file)

Plug in the charger and close games and heavy apps. Then:

```powershell
cd $HOME\yt_niches
git pull
.\.venv\Scripts\python.exe scripts\benchmark_llm.py --out llm_benchmark_4b.json
```

While it runs, a second PowerShell window can show the live split between GPU and CPU:

```powershell
ollama ps
```

Paste `llm_benchmark_4b.json` (and the `ollama ps` line) back. The report contains:
- **GPU offload:** `memory_fit.gpu_percent`, plus `ollama ps` PROCESSOR
- **VRAM use:** `memory_fit.size_vram_gb`, plus nvidia-smi before, while loaded, and after unload
- **Speed:** `median_tokens_per_s`, plus load time
- **Response quality:** distinct titles, title length, reasons present, no clickbait phrases, and the full generated text for review
- **Evidence grounding:** cited IDs exist, and no numbers that aren't in the evidence

The benchmark evidence is synthetic. It tests the model's behaviour, not real YouTube data.

### When qwen3:8b would be proposed

Only if the 4B results show a genuine need, meaning at least one of these:
- it fails grounding in any trial
- it fails editorial quality checks repeatedly
- its output, reviewed by you, is too shallow to be useful

Slow speed alone isn't a reason, because 8B would be slower still on 6 GB. Any 8B proposal comes back to you with its download size and expected fit, before anything is downloaded.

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
