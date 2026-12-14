# Local AI setup: HP Victus 15-fa1xxx (PROPOSED, not applied)

**Status:** Ollama is **not installed yet**; you'll install it yourself with Part A. Configuration approved for documentation and local testing (2026-12-14), `qwen3:4b` only. No environment variables have been applied and no model downloaded. You run every command yourself, and each later step waits for your confirmation.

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

## Part A: Install Ollama on Windows 11 (you do this; nothing is done remotely)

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

This check needs **no model**. The real proof of GPU offload (`ollama ps` showing `100% GPU`) comes later, after you approve the `qwen3:4b` download.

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
2. downloading `qwen3:4b`, which stays our first proposed model
3. running the benchmark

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

### Step 0: Read-only checks (changes nothing). Only after Part A is done and reviewed.

```powershell
# Part A must be complete. If this errors, go back to Part A.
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
