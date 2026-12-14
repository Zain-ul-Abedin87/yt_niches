# Open-source research

Checked 2026-12-14. Nothing was cloned, installed or run except the official MCP SDK
(`mcp` on PyPI), which is now a dependency.

## Decisions for this project

| Candidate | Decision | Why |
|---|---|---|
| modelcontextprotocol/python-sdk | **Integrated** (`mcp==2.3.0`, MIT) | Powers `backend/app/mcp_server.py`. Its CI runs on Windows (per the research below). |
| AgriciDaniel/youtube-scout | **Study only** (agent said Adapt) | MIT, but everything reusable (the API wrapper, quota class, error classification) already exists in `collectors/youtube_client.py` and `collectors/quota.py`, with tests. Its headline outputs (engagement, views per day, views per subscriber) are derived metrics we may not show. Copying it would add code without adding capability. |
| mrabr381/open-vidiq | **Study only** (agent said Adapt) | MIT, but its README describes it as an outlier tool ("views vs. its own median", "velocity"), which is prohibited here without approval. Its API client duplicates ours. |
| parths301/topic-radar | **Reject** | Licence is CC BY-NC 4.0 (checked the LICENSE file myself). Its README says its autocomplete and captions features use "unofficial endpoints". |
| springmusk026/Open-Monitor-YT | **Reject** | Custom non-commercial licence. Scrapes channel pages through Firecrawl, a paid service. |
| spiritpaper/outlier-lab | **Study only** | MIT Chrome extension that scrapes search/watch pages, autocomplete and captions. |
| sentien-labs/youtube-niche | **Study only** | Archived (`archived: true`). Uses transcript scraping, pytrends and opportunity scores. |
| FlorianBruniaux/youtube-video-insights | **Study only** | No LICENSE file (404), so all rights reserved by default. yt-dlp is its core. Its idea of a read-only MCP server with validated arguments matches what we built, but no code was taken. |
| googleapis/google-api-python-client, sns-sdks/python-youtube | **Optional, not needed** | Licences are fine, but our own ~160-line httpx client already sends the key in a header, batches 50 IDs per call, tracks quota and is tested. |
| eat-pray-ai/yutu | **Optional external tool** | Apache-2.0 Go CLI, but it needs OAuth and is built for writing to YouTube, which is outside this project's scope. |
| Others in Part B below | Study only / Reject | Scraping, transcript extraction or derived scores. Details below. |

**What I checked myself**, rather than taking the agent's word:
- Licence, `pushed_at` and `archived` for all 7 assigned repos, via `gh api search/repositories`. All match.
- topic-radar's licence file.
- That youtube-video-insights has no LICENSE file.
- The scraping and derived-metric statements in the READMEs of topic-radar, youtube-scout and open-vidiq.

Everything else in the appendix is the research agent's work, with a cited source for each
claim. It hasn't been re-verified line by line.

**Result:** no third-party code was copied into the project. The only adopted component is
the MCP SDK. Of the patterns the research flagged as worth borrowing, two were already in
place (API key in a header, quota counted on failed calls). The third, a read-only MCP with
validated arguments, is now built.

**Limits of the research:** the session's network proxy blocked GitHub's per-repo API
endpoints. Last-commit dates were not determined (`pushed_at` is used instead), and three
repos weren't in GitHub's code index, so their file trees and test counts are partial.

---

# Appendix: research agent report


Checked: 2026-12-14. No repository was cloned, installed or run.

## Method and limits (read first)

- `gh api repos/{o}/{r}`, `repos/{o}/{r}/license`, `repos/{o}/{r}/commits` and `repos/{o}/{r}/git/trees` all returned HTTP 403 from the session proxy ("GitHub access to this repository is not enabled for this session"). GraphQL and `repositories/{id}` paths are also blocked. I did not attach credentials, because the only remedy offered was push-level access to third-party repos.
- What I used instead:
  - **Metadata**: `gh api search/repositories -f q='repo:{o}/{r}'`. Fields: `license.spdx_id`, `pushed_at`, `archived`, `open_issues_count`, `stargazers_count`, `language`, `default_branch`, `created_at`.
  - **File trees**: `gh api search/code -f q='repo:{o}/{r}'` (paginated). GitHub's code index can be incomplete, and it caps results at 1000. Three candidates are **not indexed at all**: open-vidiq, topic-radar and youtube-niche. For those I fetched known file paths and paths named in the README. Test-file counts are therefore "files visible in the code index".
  - **File contents**: `https://raw.githubusercontent.com/{o}/{r}/{default_branch}/{path}`, for READMEs, LICENSE files, dependency files, CI workflows and selected source files.
- **Last commit date: not determined for any repo.** The commits endpoint is blocked. Commit search (`search/commits`) needs a text term and returned stale or partial results; for example, it found no youtube-scout commit after 2026-09-12, although `pushed_at` is 2026-10-30. I report `pushed_at` instead.
- **Policy rule applied to the target project**: no scraping (yt-dlp, youtube-transcript-api, watch/search page or autocomplete scraping, innertube/youtubei, timedtext interception) and no derived metrics (outlier scores, views/day, ratios, rankings, engagement %).

---

## Part A: assigned candidates

### 1. AgriciDaniel/youtube-scout

- **Exists**: yes (search/repositories total_count=1). Default branch `main`.
- **License**: MIT (`license.spdx_id`; `LICENSE` file present in the code index).
- **Maintenance**: pushed_at 2026-10-30T11:24:30Z; archived=false; open_issues_count=2; stars=99; created 2026-09-11. Last commit: not determined.
- **Language / deps**: Python. `requirements.txt` and `pyproject.toml` list only `openpyxl>=3.1.5,<4.0.0`. The HTTP code uses stdlib `urllib` (`scripts/scout.py`). yt-dlp is optional and called as a subprocess (README "Installation"; `scout.py` lines 638 and 1168).
- **Architecture**: a single-file Claude Code skill (`scripts/scout.py`, 1837 lines, plus `SKILL.md`). Pipeline per README "Architecture": `search.list` → `videos.list` → `channels.list` → `videoCategories.list`, then optional `commentThreads.list`, writing an `.xlsx` workbook (Videos, Channels, Summary, Comments and Transcripts sheets).
- **Windows**: not determinable. The install scripts are bash only (`install.sh`, `uninstall.sh`); the README section is titled "Manual install (Unix, macOS, Linux)"; CI runs on `ubuntu-latest` only (`.github/workflows/ci.yml`). The core Python uses stdlib and `pathlib`; I saw no POSIX-only calls in the lines I read.
- **APIs / costs**: a YouTube Data API v3 key (`YOUTUBE_API_KEY` env, `~/.config/scout/.env` or `SCOUT_ENV_FILE`). No paid APIs. Optional local Whisper transcription (`--transcribe`).
- **Tests / CI**: `tests/test_scout.py` (45 `def test` functions) and `tests/test_repo_hygiene.py`, with fixtures. CI has 4 jobs: pytest on Python 3.10/3.12/3.14, ruff, detect-secrets plus a credential-pattern scan of history, and an installer smoke test.
- **Policy**:
  - Scraping: the `--hooks`, `--download` and `--transcribe` flags use **yt-dlp**, pull json3 captions and fetch "replay heatmap" data (README "Flags"; `scout.py` `probe_video`, `_run_ytdlp_json`, `_fetch_json`, `heatmap_hotspots`).
  - Derived metrics: **engagement %**, **views per day ("momentum")**, **views per subscriber ("breakout")**, and ranking by these (README "Flags" `--sort`; `scout.py` `engagement_pct`, `sort_rows`).
  - The default path (no flags) is Data API only, but it still computes and sorts by those metrics.
- **Security**: the CI secret scanning above. The key is sent as a `key=` query parameter (`yt_get`). `subprocess.run` uses list args, without `shell=True`.
- **Reusable**: `yt_get` plus `classify_error` (stdlib HTTP with retry on 5xx and quota/key error mapping), `Quota` (separate counters for search calls and units), `search_ids`, `fetch_videos`, `fetch_channels`, `fetch_categories`, `fetch_comments`, `parse_iso_duration`, `parse_env_file` and `load_api_key`. Integration complexity: **low–medium**, because the parts must be lifted out of a 1.8k-line single file and the metric and yt-dlp paths stripped.
- **Classification: Adapt.** It is MIT and its Data API client functions are policy-clean, but the yt-dlp, heatmap and derived-metric code must be left out.

### 2. parths301/topic-radar

- **Exists**: yes. Default branch `main`. Not in GitHub's code index (search/code total_count=0, incomplete_results=true).
- **License**: **CC BY-NC 4.0**. The API reports `NOASSERTION`/"Other"; `LICENSE` starts "Attribution-NonCommercial 4.0 International"; `pyproject.toml` says `license = { text = "CC-BY-NC-4.0" }` with the classifier "License :: Other/Proprietary License". This is a non-commercial licence, not an OSI open-source licence.
- **Maintenance**: pushed_at 2026-11-07T16:14:27Z; archived=false; open_issues_count=0; stars=3; created 2026-11-07. Last commit: not determined.
- **Language / deps**: Python, a single file `topic_radar.py` (2374 lines). `dependencies = []` in `pyproject.toml`. Uses stdlib `sqlite3` and `subprocess`.
- **Architecture**: a CLI with a SQLite store (`topic_radar.py` line 570) and a Claude Code skill (`skills/topic-radar/SKILL.md`, `radar.sh`). Commands include scan, seed, research, report, brief, mine, channel, track and transcript (README "All commands").
- **Windows**: likely limited. CI runs ubuntu and macos only (`.github/workflows/tests.yml`). The code calls `pbpaste`/`pbcopy` (lines 1773 and 1788) and prints a launchd plist (line 2186). The installers are bash (`install.sh`, `radar.sh`). The README says "recent Macs and most Linux systems".
- **APIs / costs**: a YouTube Data API key (stored in `~/.config/topic-radar/.env`, file mode 0o600, lines 1616–1619). Also Wikipedia pageviews (`wikimedia.org`), YouTube autocomplete and public captions. No paid APIs.
- **Tests / CI**: CI runs `python -m unittest discover -s tests` across a 4-job OS/Python matrix. Test-file count: not determined (repo not indexed).
- **Policy**: **scraping**:
  - `https://suggestqueries.google.com/complete/search` (autocomplete, line 1085)
  - `https://www.youtube.com/youtubei/v1/player` (innertube, line 1129)
  - The README states these are "unofficial endpoints that YouTube's terms may not allow".

  **Derived metrics**: an outlier multiple ("Score 19.0x"), VPH, a Comp score of 0–100, and a "Make now … Skip" decision score (README).
- **Security**: the key is stored with mode 0o600 and is hidden from errors (README "Privacy and safety"). There is a `curl | bash` installer option.
- **Reusable**: none can be reused under the licence.
- **Classification: Reject.** The CC BY-NC 4.0 licence does not permit integration, and the code uses autocomplete and innertube scraping and outlier scoring.

### 3. spiritpaper/outlier-lab

- **Exists**: yes. Default branch `main`.
- **License**: MIT (`license.spdx_id`; `LICENSE` reads "MIT License, Copyright (c) 2026 spiritpaper").
- **Maintenance**: pushed_at 2026-10-23T17:26:36Z; archived=false; open_issues_count=0; stars=1; created 2026-10-14. Last commit: not determined.
- **Language / deps**: JavaScript, a Chrome MV3 extension (`manifest.json` manifest_version 3). `package.json` has no dependencies (only `node --test`). It also has a Go companion app (`companion/*.go`, `companion/ytdlp.go`).
- **Architecture**: the background service worker (`src/background/*.js`) calls the YouTube APIs and caches results in extension storage. Content scripts inject outlier badges and panels into youtube.com, and extension pages provide the boards and labs. An optional Go native-messaging companion downloads videos via yt-dlp.
- **Windows**: supported per evidence: `scripts/update.cmd`, `scripts/update.ps1`, `companion/proc_windows.go`, `companion/register_windows.go`, and a README install path `C:\Users\<you>\Outlier Lab`. It runs inside Chrome.
- **APIs / costs**: a YouTube Data API v3 key; optional Google OAuth (Analytics). Optional AI hosts include OpenAI, Anthropic, Gemini and OpenRouter (paid or BYO key), or local Ollama/LM Studio (`manifest.json` `optional_host_permissions`).
- **Tests / CI**: 22 `test/*.test.js` files plus `companion/companion_test.go`. CI (`ci.yml`) runs a syntax check, `npm test`, and `go vet`/`go test`.
- **Policy**: **heavy scraping**:
  - `fetch(${YT}/results?search_query=…)`, which scrapes the search results page (`src/background/youtube.js:417`)
  - the watch page for the "Most replayed" heatmap (`youtube.js:471–481`)
  - autocomplete (`suggestqueries.google.com`, `youtube.js:442`)
  - a MAIN-world XHR hook that copies `/api/timedtext` caption responses (`src/content/page-hook.js`)
  - yt-dlp in the companion app

  **Derived metrics**: outlier score = views ÷ median of the last 30 same-format videos (README), plus hit rate, growth and forecasts.
- **Security**: broad host permissions (`www.youtube.com/*`, `suggestqueries`, etc.); fetches with `credentials: 'include'` (`youtube.js:471`); it monkey-patches `XMLHttpRequest` in YouTube's page context.
- **Reusable**: as design reference only. The UI concepts and the quota-caching ideas in `docs/reference/quota.md` (doc not read in full). Complexity: high (different stack).
- **Classification: Study only.** The licence is MIT, but the core functionality depends on scraping and outlier metrics, and it is a JS browser extension rather than a Python service.

### 4. springmusk026/Open-Monitor-YT

- **Exists**: yes. Default branch `main`.
- **License**: **custom "Business Source License 1.1" text, not standard OSS**. The API reports `NOASSERTION`. `LICENSE` §3: "Commercial use requires a separate commercial license", including "internal business purposes". Change Date 2029-06-19, after which it becomes MIT.
- **Maintenance**: pushed_at 2026-06-26T10:02:26Z (more than 5 months ago); archived=false; open_issues_count=0; stars=3. Last commit: not determined.
- **Language / deps**: TypeScript. Next.js 15, Prisma (PostgreSQL), BullMQ with ioredis, `firecrawl`, `openai`, axios and Shadcn UI (`package.json` dependencies).
- **Architecture**: a Next.js app with API routes (`app/api/**`), a BullMQ poller worker (`workers/poller.ts`), Firecrawl scraping of channel pages (`lib/scraper/firecrawlClient.ts`), a diff engine (`lib/diff/differ.ts`) and LLM "insights" (`lib/llm/insights/*`).
- **Windows**: not determinable. It needs PostgreSQL and Redis, or Docker Compose (`docker-compose.yml`).
- **APIs / costs**: **Firecrawl API key (a paid service)** plus an LLM key (OpenAI, Anthropic, Groq or Ollama) (README "Prerequisites"). It does **not** use the YouTube Data API.
- **Tests / CI**: no test files and no `.github/workflows` in the code index (`package.json` has a `vitest` script).
- **Policy**: **scraping** of `https://www.youtube.com/@{handle}` via Firecrawl (`firecrawlClient.ts:114–118`). The README says "It scrapes competitor YouTube channels via Firecrawl". It also derives LLM insights and A/B detection.
- **Security**: config, including the LLM and Firecrawl keys, is stored in the DB `AppConfig` table (`.env.example` comment). Admin routes exist (`app/api/admin/*`); I did not check their auth.
- **Reusable**: none.
- **Classification: Reject.** The licence is non-commercial/BSL-style, it scrapes via a paid service, and it does not use the Data API.

### 5. sentien-labs/youtube-niche

- **Exists**: yes, and **archived=true**. Not in the code index.
- **License**: MIT (`license.spdx_id`; `LICENSE` "Copyright (c) 2026 vswarm-ai").
- **Maintenance**: pushed_at 2026-07-02T02:49:37Z; **archived**; open_issues_count=4; stars=3. Last commit: not determined.
- **Language / deps**: Python. `requests`, **`youtube-transcript-api`**, **`pytrends`** and `anthropic` (`requirements.txt`, `pyproject.toml`).
- **Architecture**: a CLI (`youtube_niche/cli.py`, 648 lines) expands a niche into candidate topics, pulls Data API search/videos/channels/commentThreads, and scores signals A–J. It writes CSV and Markdown, with a SQLite response cache (`youtube_niche/cache.py`) and LLM calls via SDK or CLI subprocess (`youtube_niche/llm.py`).
- **Windows**: not determinable. CI is ubuntu-only and uses bash `shopt` (`.github/workflows/ci.yml`); the README uses `source venv/bin/activate`.
- **APIs / costs**:
  - YouTube API key or OAuth
  - Anthropic API (paid) or CLI LLMs (codex/claude/grok)
  - **SerpAPI** as a fallback (`SERPAPI_KEY`; free tier of 250 searches/month per `.env.example`)
  - Google Trends via unofficial pytrends
- **Tests / CI**: CI runs pytest, a keyless smoke test and community CSV validation. Test-file count: not determined (repo not indexed).
- **Policy**: **scraping**: youtube-transcript-api (transcripts), YouTube autocomplete expansion (README "Usage": "YouTube autocomplete by default"), and pytrends. **Derived metrics**: `opportunity = confidence × demand_gate × geomean(...)`, outlier (views ÷ estimated subscribers-at-publish), views/day and CPM estimates (README "Signals").
- **Security**: `llm.py` uses `subprocess.run` with list args (lines 106 and 152), without `shell=True`.
- **Reusable**: `youtube_niche/cache.py` is a 44-line SQLite key/value cache keyed by a SHA-256 of the request, with a TTL. It is MIT and policy-neutral, but trivial to rewrite. Complexity: low.
- **Classification: Study only.** The repo is archived, and its core relies on transcript, autocomplete and Trends scraping plus opportunity scoring; only the trivial cache pattern is reusable.

### 6. mrabr381/open-vidiq

- **Exists**: yes. Not in the code index.
- **License**: MIT (`license.spdx_id`; `LICENSE` "Copyright (c) 2026 Muhammad AbuBakar Azam (mrabr381)").
- **Maintenance**: pushed_at 2026-12-08T20:45:52Z; archived=false; open_issues_count=0; stars=5; created 2026-11-19 (less than a month old). Last commit: not determined.
- **Language / deps**: Python ≥3.10. `requests==2.32.3`, `streamlit==1.40.1`, `google-generativeai==0.8.5` (optional at runtime) and `python-dotenv==1.0.1` (`requirements.txt`, `pyproject.toml`).
- **Architecture**:
  - `openvidiq/youtube_api.py` (208 lines): Data API client, using `channels.list` (`forHandle`/`id`), the uploads playlist via `playlistItems.list`, and `videos.list`. It uses `search.list` only for plain-name channel resolution.
  - `analysis.py`: metrics.
  - `generate.py`: local or Gemini title generation.
  - `outputs.py`: Markdown and CSV reports.
  - `app.py`: Streamlit UI.
- **Windows**: README Quickstart gives `# Windows: .venv\Scripts\activate`. I saw no POSIX-only calls in the files I read. CI is ubuntu-only.
- **APIs / costs**: a YouTube Data API key (`YOUTUBE_API_KEY`); optional Gemini key (`GEMINI_API_KEY`, "free tier"). No other paid services.
- **Tests / CI**: `tests/test_analysis.py` (9 `def test` functions) and `tests/conftest.py`. Other test files: not determined. CI runs `pytest` on ubuntu with Python 3.12 (`.github/workflows/ci.yml`).
- **Policy**: the API client is **clean**: only `https://www.googleapis.com/youtube/v3` is called (`youtube_api.py:23`). **Derived metrics are the product's core**: outlier score (views ÷ channel median), velocity (views ÷ days), keyword "lift" and posting windows (README "What it produces"; `analysis.py` `find_outliers`, `enrich_videos`).
- **Security**: the key is sent as a `key=` query parameter; `.env` is gitignored per README guidance; timeouts are set (30 s). No eval/exec/subprocess found by grep.
- **Reusable**: from `youtube_api.py`: `_get` (error mapping for 400/403/quota), `extract_channel_ref` (ID / @handle / URL / name parsing), `resolve_channel` (cheap `forHandle` before search), `fetch_channel_videos` (UC→UU uploads playlist, 50-id batching) and `parse_duration_iso8601`. Integration complexity: **low** (one small self-contained module whose only dependency is `requests`).
- **Classification: Adapt.** It is MIT, and `youtube_api.py` is a small, clean Data API client that fits the target as is; `analysis.py`, `generate.py` and the Streamlit UI are excluded as derived metrics or out of scope.

### 7. FlorianBruniaux/youtube-video-insights

- **Exists**: yes. Default branch `main`.
- **License**: **none detected by the API** (`license: null`). There is no `LICENSE` file at `main` (raw HTTP 404; not in the code index), even though `pyproject.toml` declares `license = "MIT"` and the README has an MIT badge and "## License / MIT". Without a licence text, the safe reading is **all rights reserved** until the author adds a LICENSE file.
- **Maintenance**: pushed_at 2026-12-01T12:04:11Z; archived=false; open_issues_count=9; stars=26. Last commit: not determined.
- **Language / deps**: Python ≥3.11. `click`, `httpx`, `InquirerPy` and **`yt-dlp`** (required dependency). Optional extras: `mcp>=2,<3`, `mlx-lm` and `curl-cffi` ("impersonation") (`pyproject.toml`). It also has an Astro web frontend (`web/package.json`).
- **Architecture**: acquires VTT subtitles via yt-dlp, then builds a SQLite catalog (`catalog.sqlite3`), an FTS5 passage index (`.search/search-v1.sqlite3`) and a research state DB. LLM insight extraction uses cc-bridge, Ollama, MLX, Anthropic or an OpenAI-compatible endpoint. A read-only MCP server (`src/yt_insights/mcp_server.py`, 390 lines) exposes 4 tools: `list_corpora`, `search_videos`, `search_passages` and `get_passage`.
- **Windows**: not determinable. The README shows `brew install yt-dlp`, MLX (Apple-only), shell runbooks (`runbook/run-channel.sh`, `.claude/hooks/yt-channel-router.sh`) and ubuntu CI.
- **APIs / costs**: no YouTube API key needed (it uses yt-dlp). Optional Anthropic API (paid) or local LLMs.
- **Tests / CI**: 54 `test_*.py` files in the code index, including `tests/test_mcp_server.py`. CI (`.github/workflows/ci.yml`) includes web build verification plus Python gates (only partly read).
- **Policy**: **scraping is foundational**. yt-dlp is the acquisition layer, and the README states "`catalog discover` currently reuses the repository's unofficial `yt-dlp` collector … not a compliance claim". It also produces derived "Shorts scores" (score/5).
- **Security**: the MCP tools are annotated read-only and validate argument types and sizes (`mcp_server.py` `_has_invalid_tool_arguments`, `_clip`). It requires absolute DB paths.
- **Reusable**: design reference only. The read-only MCP tool pattern over SQLite FTS5 is a good model for the target's own MCP surface. Complexity: high (no licence; the acquisition layer is incompatible).
- **Classification: Study only.** No licence file means nothing can be copied, and acquisition is yt-dlp based; its read-only MCP and FTS5 design is still worth reading.

---

## Part B: additional projects found via `gh api search/repositories`

Queries used, each with `pushed:>2025-12-14` where shown:
- `youtube data api v3 in:name,description,topics language:python`
- `youtube mcp server`
- `youtube competitor channel monitor`
- `youtube keyword research`
- `youtube thumbnail analysis`
- `claude code skill youtube`
- direct `repo:` lookups for the official SDKs

### 8. googleapis/google-api-python-client (official Data API client)

- **Exists**: yes. **License**: Apache-2.0. pushed_at 2026-12-12; archived=false; open_issues=51; stars=8996.
- **Deps** (`setup.py` `install_requires`): `httplib2`, `google-auth`, `google-auth-httplib2`, `google-api-core` and `uritemplate`; `python_requires>=3.10`.
- **Architecture**: a discovery-based client for all Google APIs, with cached discovery documents (README "Version 2.0 Release"). The README says it is "**in maintenance mode** … critical bugs and security issues … no new features" and that the package is "at least 50 MB larger".
- **Windows**: not evidenced by CI (`.github/workflows/main.yml` runs ubuntu-latest only). It is pure Python.
- **APIs / costs**: the user's own API key (`build("youtube","v3",developerKey=...)`) or OAuth. Free.
- **Tests**: 14 `tests/*.py` files in the index, plus `noxfile.py`.
- **Policy**: clean (official client; no scraping; no metrics).
- **Reusable**: the whole library as a dependency. Complexity: low. Note the 50 MB+ package size and the maintenance-mode status; a thin `httpx`/`requests` wrapper over the few needed endpoints is a lighter alternative.
- **Classification: Integrate.** It is the official, Apache-2.0, policy-clean client, usable directly as a dependency, though a lightweight wrapper may be preferable for size.

### 9. modelcontextprotocol/python-sdk (official MCP SDK)

- **Exists**: yes. **License**: MIT. pushed_at 2026-12-14; archived=false; open_issues=220; stars=25150.
- **Deps** (`pyproject.toml`): anyio, `httpx2`, `mcp-types`, pydantic, starlette, python-multipart, sse-starlette, uvicorn, jsonschema, pyjwt[crypto] and opentelemetry-api, plus **`pywin32` on `sys_platform == 'win32'`**. `requires-python >=3.11`.
- **Architecture**: v2 API, `from mcp.server import MCPServer` (README). README links a "What's new in v2" page and a migration guide. Transports: stdio, Streamable HTTP and SSE. The starlette/uvicorn base fits a FastAPI app.
- **Windows**: **CI tests on `windows-latest`** (`.github/workflows/shared.yml` line 67: `os: [ubuntu-latest, windows-latest]`).
- **Tests**: 271 `.py` files under `tests/` in the code index; 10 workflows.
- **Policy**: N/A (protocol SDK).
- **Reusable**: as a dependency for a read-only MCP surface. Complexity: low–medium. Pin `mcp>=2,<3`; v1 code that uses `FastMCP` needs migration, as `pauling-ai/youtube-mcp-server`'s `pyproject.toml` comment notes.
- **Classification: Integrate.** It is the official, MIT-licensed, Windows-tested SDK.

### 10. sns-sdks/python-youtube (`pyyoutube` wrapper)

- **Exists**: yes. Default branch `master`. **License**: MIT. pushed_at 2026-04-17; archived=false; open_issues=15; stars=352.
- **Deps** (`pyproject.toml`, Poetry): `requests`, `requests-oauthlib`, `isodate` and `dataclasses-json`; Python ^3.9.
- **Architecture**: typed dataclass models (`pyyoutube/models/*.py`) and a resource-per-endpoint client (`pyyoutube/resources/*.py`, e.g. `videos.py`, `channels.py`, `search.py`, `comment_threads.py`, `playlist_items.py`), plus a legacy `api.py`.
- **Windows**: CI matrix is ubuntu-latest only, Python 3.9–3.14 (`.github/workflows/test.yaml`). Pure Python.
- **Tests**: 56 test files under `tests/`, plus 158 `testdata/` fixtures.
- **Policy**: clean (Data API wrapper only; no scraping endpoints in the file tree).
- **Reusable**: the whole library as a lighter alternative to google-api-python-client, or `pyyoutube/models/*` as typed response models. Complexity: low.
- **Classification: Integrate (optional).** It is MIT, policy-clean and much lighter than the Google client; the last push was 8 months ago, so check the release cadence before committing to it.

### 11. pauling-ai/youtube-mcp-server

- **Exists**: yes. **License**: MIT. pushed_at 2026-10-23; archived=false; open_issues=8; stars=44.
- **Deps** (`pyproject.toml`): `mcp>=1.30.0,<2` (FastMCP v1 API), `google-api-python-client`, `google-auth`, `google-auth-oauthlib`, `google-auth-httplib2` and **`youtube-transcript-api`**.
- **Architecture**: a FastMCP v1 server with tool modules for search, channel, comments, playlists, publishing, analytics, reporting and transcripts (`src/youtube_mcp/tools/*.py`) and client-side quota tracking (`utils/quota.py`). About 40 tools per the description.
- **Windows**: not determinable (`publish.sh` only; no CI workflows in the index).
- **APIs / costs**: an OAuth client secret is required for most tools (`~/.youtube-mcp/token.json`). Scopes include `youtube`, `youtube.upload`, `youtube.force-ssl` and `yt-analytics-monetary.readonly` (`auth.py` lines 17–28). Optional `YOUTUBE_API_KEY` for public data.
- **Tests**: 11 `tests/test_*.py` files; no CI workflow found.
- **Policy**: **scraping**: `youtube_search_suggestions` calls `suggestqueries-clients6.youtube.com` with a spoofed `User-Agent: Mozilla/5.0` (`tools/search.py` lines 87–118), and the youtube-transcript-api fallback is described as "scraping fallback" in the README. It also has write and upload tools.
- **Security**: very broad OAuth scopes, including write, upload and monetary.
- **Reusable**: the tool-module layout and `utils/quota.py` idea (file not read). Complexity: medium.
- **Classification: Study only.** It is MIT, but it relies on autocomplete and transcript scraping, broad write scopes and the outdated MCP v1 API.

### 12. pandich93/youtube-niche-finder

- **Exists**: yes. **License**: MIT. pushed_at 2026-12-11; archived=false; open_issues=5; stars=62.
- **Deps** (`backend/requirements.in`): `mcp[cli]>=2.0,<3`, requests, python-dotenv, numpy, langdetect, **psycopg2-binary** (PostgreSQL), fastembed, pillow, cryptography, **fastapi**, uvicorn, httpx and sentry-sdk.
- **Architecture**: a FastAPI backend with domain/application/infrastructure layers (`backend/`) on Postgres with pgvector, a scheduler worker, a web dashboard (`frontend/`), a Chrome extension (`extension/`) and an MCP server with 100 tools, run via Docker Compose (`docker-compose.yml`, which also starts Caddy and Ollama).
- **Windows**: not determinable. Docker-first; scripts are `.sh`; CI is ubuntu-only.
- **APIs / costs**: a YouTube Data API key and optional OAuth (read-only). Optional OpenRouter (paid) or Ollama. Telegram notifications.
- **Tests**: 145 `test_*.py` files in the index (`backend/tests`). CI covers ruff, an API-doc check, dashboard smoke tests with Chromium, and pytest with coverage.
- **Policy**:
  - **Non-Data-API sources**: YouTube RSS `https://www.youtube.com/feeds/videos.xml` (`backend/infrastructure/youtube/rss.py:16`), and thumbnail downloads from `i.ytimg.com` for 64-bit dHash fingerprinting (`backend/infrastructure/thumbnails.py`).
  - **Derived metrics are central**: outlier multipliers, views/hour, acceleration, a 0–100 niche score, and RPM and revenue ranges (README "What it does for you").
  - No yt-dlp, transcript-api, innertube or suggestqueries matches in the files I fetched.
- **Security**: the API key is sent in the `X-Goog-Api-Key` header, not the URL (`youtube/client.py` line 241 comment); OAuth refresh tokens are encrypted with Fernet (requirements comment); `infrastructure/redact.py` and `notify/urlguard.py` exist.
- **Reusable**: `backend/infrastructure/youtube/client.py` (430 lines): an uploads-playlist strategy, an ISO-8601 duration parser and the header-based key. Its quota reservation/refund logic is coupled to Postgres meta keys and multi-user plans. The module docstring makes quota claims (a separate 100-call/day `search.list` bucket from 2026-06-01, and `videos.batchGetStats`) that I did not verify. Complexity: medium–high.
- **Classification: Study only.** It is MIT, but its value is derived metrics on a Postgres/Docker stack; the header-key and uploads-playlist patterns are worth copying as ideas.

### 13. eat-pray-ai/yutu

- **Exists**: yes. **License**: Apache-2.0. pushed_at 2026-12-14; archived=false; open_issues=13; stars=750.
- **Language / deps**: Go (`go.mod`): `google.golang.org/api`, `modelcontextprotocol/go-sdk`, cobra, `golang.org/x/oauth2`, `zalando/go-keyring` and Google ADK/genai.
- **Architecture**: a CLI per resource (`cmd/video`, `cmd/channel`, `cmd/comment`, etc.) and an MCP server that wraps the same commands, with an optional agent mode (Gemini by default; OpenAI or Anthropic build tags).
- **Windows**: yes. The README has a WinGet badge (`winget install yutu`) and a "Windows" install section. CI (`test.yml`) runs ubuntu only.
- **APIs / costs**: **OAuth required** (`client_secret.json`, `youtube.token.json` in `~/.config/yutu`; README "Prerequisites"). Optional paid LLM keys for agent mode.
- **Tests**: 46 `_test.go` files; workflows include codeql, test and publish.
- **Policy**: Data API via the official Go client. It is focused on channel management and writes (upload, comments, playlists). I saw no scraping in the README.
- **Reusable**: none at code level (Go). It could serve as an external MCP for owners who want OAuth write operations. Complexity: high for code reuse.
- **Classification: Optional external tool.** It is Apache-2.0, maintained and Windows-installable, but it is Go, needs OAuth, and is write-oriented, which is outside the target's API-key read-only scope.

### 14. ZubeidHendricks/youtube-mcp-server

- **Exists**: yes. **License**: MIT. pushed_at 2026-08-08; archived=false; open_issues=18; stars=621.
- **Deps** (`package.json`): `@modelcontextprotocol/sdk ^1.1.1`, `googleapis`, `dotenv` and **`youtube-transcript`**. `src/functions/content/download.ts` imports **`ytdl-core`** and `fluent-ffmpeg`, which are not in `package.json` dependencies.
- **Architecture**: a TypeScript MCP server with tools for videos, channels, playlists and transcripts (`src/functions/*`, `src/services/*`).
- **Windows**: not determinable (Node; CI on ubuntu).
- **APIs / costs**: up to three keys, `YOUTUBE_API_KEY`, `YOUTUBE_API_KEY2` and `YOUTUBE_API_KEY3`. The README says "When a request fails because a key has exhausted its quota, the server retries the same request with the next configured key".
- **Tests**: only `scripts/smoke-test.mjs` (CI runs build plus the smoke test).
- **Policy**: **scraping** (the youtube-transcript package; ytdl-core in `download.ts`). **Rotating keys on quota exhaustion is a quota-circumvention pattern**; check it against the YouTube API Services Developer Policies.
- **Reusable**: none.
- **Classification: Reject.** It relies on transcript and download scraping and quota-rotation behaviour.

### 15. AgriciDaniel/claude-youtube

- **Exists**: yes. **License**: MIT. pushed_at 2026-04-10 (8 months ago); archived=false; open_issues=3; stars=999.
- **Architecture**: a Claude Code skill. `skills/claude-youtube/SKILL.md` has 14 sub-skills (`sub-skills/*.md`), reference guides (`references/*.md`), channel templates and 4 Python execution scripts (`execution/fetch_channel_data.py`, `fetch_video_analytics.py`, `search_competitor_videos.py`, `fetch_transcript.py`) plus `utils/quota_tracker.py` and `utils/youtube_auth.py`. No requirements file in the index.
- **Windows**: **yes for install**: `install.ps1` and `uninstall.ps1` exist alongside `.sh`.
- **APIs / costs**: optional YouTube API key (`YOUTUBE_API_KEY`) or OAuth. Optional **DataForSEO MCP (a paid service)**. Optional NanoBanana MCP (`GEMINI_API_KEY`) for AI thumbnails (README "Requirements").
- **Tests**: none in the index; no CI test workflow (only dependabot and issue templates).
- **Policy**: `fetch_transcript.py` uses **yt-dlp** via subprocess (README: "Transcript extraction via yt-dlp"). The `/youtube ideate` command ranks ideas and gives "revenue potential" (README).
- **Reusable**: the prompt and reference docs (`references/*.md`) as content ideas for a skill; `utils/quota_tracker.py` (201 lines, not read in full). Complexity: low for docs, medium for code.
- **Classification: Study only.** It is MIT, but transcript fetching uses yt-dlp and the guidance relies on a paid DataForSEO service; it is useful as a reference for Claude Code skill structure.

### 16. nikhilbhansali/youtube-data-skills

- **Exists**: yes. Default branch `master`. **License**: MIT. pushed_at 2026-08-18; archived=false; open_issues=0; stars=8.
- **Architecture**: 12 Claude Code skills (`skills/*/SKILL.md`), each with a standalone script. They use `googleapiclient.discovery.build("youtube","v3",developerKey=...)`, imported inside functions (e.g. `youtube-thumbnail-analyzer/scripts/fetch_thumbnails.py:399`). OAuth via `youtube-channel-insights/scripts/auth.py`, with credentials stored in `~/.config/youtube-skills/`. Installed via `npx skills add` (README "Installation").
- **Deps**: no dependency file. Scripts import `google-api-python-client`, `google-auth-oauthlib` and `requests`.
- **Windows**: not determinable (the install loop is bash syntax; the scripts are Python).
- **APIs / costs**: `YT_API_KEY` env; optional OAuth (read-only, plus a separate write token for `youtube-metadata-updater`). No paid services.
- **Tests**: none in the index; no CI.
- **Policy**: Data API only for metadata. Thumbnails are downloaded from `img.youtube.com/vi/{id}/maxresdefault.jpg` and similar URLs built from the video ID (`fetch_thumbnails.py:321`), not the URLs the API returns. **Derived metrics**: `velocity`, `outlier_score = views / channel_subs` and `engagement_rate` (`youtube-topic-researcher/scripts/research_topic.py:506–508`); outliers at more than 5× the median (line 539).
- **Reusable**: skill packaging and the SKILL.md layout. Complexity: low.
- **Classification: Study only.** It is MIT and uses the Data API, but every analysis script computes outlier, velocity or engagement metrics.

### 17. ahmedmostafa147/youtube-studio

- **Exists**: yes. **License**: MIT. pushed_at 2026-10-22; archived=false; open_issues=0; stars=5; created 2026-10-19.
- **Deps** (`requirements.txt`): `fastapi==0.146.0`, `uvicorn[standard]`, `httpx`, `python-dotenv`, `tzdata`, **`mcp==2.3.0`** and **`anthropic==1.15.0`**.
- **Architecture**: **very close to the target stack**: a FastAPI app (`app/main.py`), stdlib **SQLite** (`app/db.py:72`, `studio.db`), a Data API client with caching and quota accounting (`app/youtube.py`), a static web UI (`web/*.js`) and an MCP server (`mcp_server.py`).
- **Windows**: **yes**. `run.bat` creates a venv, installs requirements and runs `run.py`; the README (Arabic) has a "running on Windows" section.
- **APIs / costs**: YouTube API key; optional Google OAuth client (Desktop app); **Claude API key** for the dashboard's AI writing features (paid). `.env.example` defaults to `YT_REGION=EG`, `YT_LANG=ar`.
- **Tests**: only `tests/fake_setup.py` and `tests/run_phase2.py`; no pytest files and no CI.
- **Policy**: **scraping**: autocomplete via `suggestqueries.google.com` (`app/suggest.py`; docstring "free, no API key, no quota"). **Derived metrics**: views/hour, demand/competition scoring, estimated earnings and search-rank tracking (README feature table). It also has write features (bulk edit, A/B swap, replies) behind an opt-in `youtube.force-ssl` scope.
- **Security**: keys in a local `.env`, editable from a Settings page; the key is sent as a `key=` query parameter (`youtube.py` `call`). OAuth-token calls are never cached (`call` docstring).
- **Reusable**: `app/youtube.py` `call()` (TTL cache in SQLite plus charging quota even on failed requests) and `error_message()` (a full Data API reason-code mapping, with messages in Arabic); `app/db.py` cache/quota tables; `run.bat` as a Windows launcher pattern. Complexity: medium (coupled to `config`, `db` and `util` modules; localisation needed).
- **Classification: Study only.** It is MIT and its stack and Windows packaging match the target closely, but it mixes in autocomplete scraping, derived scores and write features; borrow patterns rather than code.

---

## Summary table

| # | Repo | License (API / file) | pushed_at | Archived | Stars | Scraping | Derived metrics | Windows evidence | Classification |
|---|---|---|---|---|---|---|---|---|---|
| 1 | AgriciDaniel/youtube-scout | MIT | 2026-10-30 | no | 99 | yt-dlp, captions, heatmap (optional flags) | engagement %, views/day, views/sub | none (bash install, ubuntu CI) | **Adapt** (API client functions only) |
| 2 | parths301/topic-radar | CC BY-NC 4.0 (API: NOASSERTION) | 2026-11-07 | no | 3 | autocomplete, innertube player | outlier x, VPH, Comp score | negative (pbpaste, launchd, bash) | **Reject** |
| 3 | spiritpaper/outlier-lab | MIT | 2026-10-23 | no | 1 | search/watch page, autocomplete, timedtext hook, yt-dlp | outlier score | yes (.cmd/.ps1, Windows Go files) | **Study only** |
| 4 | springmusk026/Open-Monitor-YT | custom BSL-1.1 (non-commercial) | 2026-06-26 | no | 3 | Firecrawl page scraping (paid) | LLM insights | not determinable (Docker/Postgres/Redis) | **Reject** |
| 5 | sentien-labs/youtube-niche | MIT | 2026-07-02 | **yes** | 3 | transcript-api, autocomplete, pytrends (+SerpAPI) | opportunity score, outlier, views/day | not determinable | **Study only** |
| 6 | mrabr381/open-vidiq | MIT | 2026-12-08 | no | 5 | none in API client | outlier, velocity, keyword lift | README venv instructions for Windows | **Adapt** (`youtube_api.py` only) |
| 7 | FlorianBruniaux/youtube-video-insights | **none detected** (pyproject says MIT, no LICENSE file) | 2026-12-01 | no | 26 | yt-dlp (core) | Shorts score | not determinable (brew, MLX, .sh) | **Study only** |
| 8 | googleapis/google-api-python-client | Apache-2.0 | 2026-12-12 | no | 8996 | none | none | pure Python (ubuntu CI) | **Integrate** |
| 9 | modelcontextprotocol/python-sdk | MIT | 2026-12-14 | no | 25150 | n/a | n/a | **CI on windows-latest** | **Integrate** |
| 10 | sns-sdks/python-youtube | MIT | 2026-04-17 | no | 352 | none | none | pure Python (ubuntu CI) | **Integrate (optional alt. to #8)** |
| 11 | pauling-ai/youtube-mcp-server | MIT | 2026-10-23 | no | 44 | autocomplete (spoofed UA), transcript-api | none seen | not determinable | **Study only** |
| 12 | pandich93/youtube-niche-finder | MIT | 2026-12-11 | no | 62 | RSS feed, i.ytimg thumbnails | outlier, VPH, niche score, RPM | not determinable (Docker) | **Study only** |
| 13 | eat-pray-ai/yutu | Apache-2.0 | 2026-12-14 | no | 750 | none seen | none seen | yes (winget) | **Optional external tool** (OAuth, write-oriented) |
| 14 | ZubeidHendricks/youtube-mcp-server | MIT | 2026-08-08 | no | 621 | youtube-transcript, ytdl-core | some | not determinable | **Reject** (also rotates keys on quota exhaustion) |
| 15 | AgriciDaniel/claude-youtube | MIT | 2026-04-10 | no | 999 | yt-dlp transcripts | idea ranking, revenue potential | install.ps1 present | **Study only** |
| 16 | nikhilbhansali/youtube-data-skills | MIT | 2026-08-18 | no | 8 | thumbnail CDN by ID | outlier, velocity, engagement | not determinable | **Study only** |
| 17 | ahmedmostafa147/youtube-studio | MIT | 2026-10-22 | no | 5 | autocomplete | VPH, demand/competition, earnings | **yes (run.bat)** | **Study only** (closest architecture match) |

### Bottom line for the target project

- **Use as dependencies**:
  - `modelcontextprotocol/python-sdk` (MIT, Windows-tested, v2 `MCPServer`).
  - Either `googleapis/google-api-python-client` (Apache-2.0; heavy and in maintenance mode) or `sns-sdks/python-youtube` (MIT, light). A thin `httpx`/`requests` wrapper of your own is also reasonable.
- **Adapt (copy with attribution, strip the non-compliant parts)**:
  - `mrabr381/open-vidiq` `openvidiq/youtube_api.py`: channel reference parsing, `forHandle` resolution, uploads-playlist paging and duration parsing.
  - `AgriciDaniel/youtube-scout` `scripts/scout.py`: `yt_get`/`classify_error`, the `Quota` class and the `fetch_*` functions.
- **Patterns worth copying as ideas only**:
  - API key in the `X-Goog-Api-Key` header (youtube-niche-finder).
  - SQLite TTL response cache that charges quota even on failed calls (youtube-studio, youtube-niche).
  - A read-only MCP over SQLite FTS5 with argument validation (youtube-video-insights).
  - `run.bat` venv bootstrap for Windows (youtube-studio).
