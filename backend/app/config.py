"""Environment-based configuration. Secrets come from env vars / .env only."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="YTI_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    youtube_api_key: str = Field(default="", repr=False)
    database_url: str = "sqlite:///data/yti.db"
    daily_quota_budget: int = Field(default=9000, ge=0)
    search_daily_budget: int = Field(default=100, ge=0)
    search_unit_cost: int = Field(default=1, ge=1)
    # YouTube API Developer Policies: non-authorized statistics may not be kept
    # longer than 30 days unless Google approves you under the derived-metrics
    # policy. Snapshots older than this are purged on every run.
    snapshot_retention_days: int = Field(default=30, ge=1, le=30)  # III.E.4: never more than 30
    # Developer Policies III.E.4.h forbids creating "new or derived data or
    # metrics" unless Google approves the client (III.L, derived-metrics
    # amendment). Keep False until approval is confirmed in writing.
    # Decision 2026-12-14: ALL derived calculations (averages, sums, views per
    # day, ratios, scores, cross-channel figures) stay off until then. Views/24h,
    # Channel avg and age were moved behind this switch on 2026-12-14.
    derived_metrics_approved: bool = False
    recent_uploads_per_channel: int = Field(default=50, ge=1, le=500)
    # Audience questions (decision 2026-12-15, owner said build now): commentThreads.list on a
    # topic's videos, keeping only comments whose text contains a question mark, shown word for
    # word. No NLP, grouping, counting or AI (those need the derived-metrics amendment). Set False
    # to hide the feature and refuse fetches, e.g. if Google says the filter isn't allowed.
    audience_questions_enabled: bool = True
    comments_per_video: int = Field(default=100, ge=1, le=100)  # one call, 1 unit, per video
    # ---- Automation (scripts/run_daily.ps1 -> `cli daily`) -------------------
    automation_discovery_enabled: bool = True
    # Phase A (owner's decision D1, 2026-12-16): after the scheduled backup, the daily run removes
    # YouTube API data older than 30 days from existing backup files, each on a temporary copy that
    # must pass an integrity check and keep every user-data row before it replaces the original.
    # Set YTI_AUTO_PRUNE_BACKUPS=false to turn it off (then clean them with `backup --prune-old`).
    auto_prune_backups: bool = True
    # Hard cap on scheduled searches per run (each is 1 unit of the 100/day search bucket).
    discovery_max_queries_per_run: int = Field(default=20, ge=0, le=100)
    weekly_report_weekday: int = Field(default=0, ge=0, le=6)  # 0 = Monday
    # Your clock, for "which day is it" decisions in the daily run (weekly report day,
    # one set of reports per day). Pakistan: 5 (no daylight saving). Not used for API dates.
    local_utc_offset_hours: float = Field(default=0, ge=-12, le=14)
    # ---- Local MCP server -------------------------------------------------
    # Read-only unless this is true. Write tools: create_research_note,
    # discover_emerging_channels (spends quota), generate_research_report.
    mcp_allow_writes: bool = False
    # Comment text (audience questions) stays out of MCP results unless this is true. Sending YouTube
    # users' comments to Claude so an AI can find "audience problems" in them is NLP on comments, which
    # docs/POLICY_COMPLIANCE.md rows 19 and 53a keep off until Google approves it. While False, the
    # brief tells Claude to use the owner's own audience-problem notes instead.
    mcp_share_audience_questions: bool = False
    # Developer Policies III.A.2: users must agree to the privacy policy before using
    # the dashboard. Only switch off for automated tests.
    require_privacy_acceptance: bool = True
    # Host names the dashboard answers to. Blocks DNS-rebinding pages from reaching the
    # local server. Add your PC's LAN name/IP only if you open the dashboard from another device.
    allowed_hosts: str = "127.0.0.1,localhost,[::1]"
    # Outside testers (e.g. through ngrok; docs/TESTER_ACCESS.md). Off unless the password has 12+
    # characters. Testers can look but not change anything; settings, automation, private analytics and
    # the JSON API stay closed to them. YTI_TESTER_HOSTS lists the tunnel's host name(s).
    tester_password: str = Field(default="", repr=False)
    tester_hosts: str = ""
    log_level: str = "INFO"
    # ---- Own-channel YouTube Analytics (private, OAuth; docs/OWN_ANALYTICS_SETUP.md) ----------
    # Off by default. While False: no OAuth, no Analytics/Reporting API call, no token use.
    own_analytics_enabled: bool = False
    # Google "Desktop app" OAuth client JSON. Relative paths are under the repo root. Keep it in
    # data/oauth/ (git-ignored, never in database backups or user-data exports).
    own_analytics_client_secrets: str = "data/oauth/client_secret.json"
    own_analytics_token_dir: str = "data/oauth"  # one token file per owned channel
    own_analytics_default_days: int = Field(default=28, ge=1, le=365)
    own_analytics_top_videos: int = Field(default=50, ge=1, le=200)  # Google's limit: 200
    own_analytics_retention_videos: int = Field(default=5, ge=0, le=20)  # one API call each
    own_analytics_auth_timeout_seconds: int = Field(default=300, ge=30, le=1800)

    # ---- Hardware profile: HP Victus 15-fa1xxx -------------------------------
    # i5-13420H (8 cores / 12 threads), 32 GB RAM, RTX 3050 Laptop 6 GB VRAM.
    # See docs/LOCAL_AI_SETUP.md. Nothing here downloads models.
    # Decision 2026-12-14 (after 4 benchmarks, 0 usable outputs): the local LLM
    # is installed but UNUSED. No feature may call Ollama while this is False.
    # Ideas and titles are not generated; topic cards are built by code.
    llm_enabled: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    # Kept for scripts/benchmark_llm.py only. No benchmark run has passed.
    llm_model: str = "qwen3:4b-instruct-2507-q4_K_M"
    # Only 4B is approved for download/testing. 8B is evaluated only if the 4B
    # benchmark shows a genuine need (user decision 2026-12-14).
    llm_candidate_models: str = "qwen3:4b-instruct-2507-q4_K_M"
    llm_num_ctx: int = Field(default=8192, ge=2048, le=32768)
    llm_max_concurrency: int = Field(default=1, ge=1, le=2)  # one LLM request at a time
    llm_keep_alive: str = "5m"  # unload after idle so VRAM is freed for the desktop
    llm_timeout_seconds: float = 180.0
    llm_temperature: float = 0.2  # research summaries, not creative writing
    # CPU-bound analysis (clustering etc.). 4 leaves 8 threads free for Windows,
    # Ollama's CPU side and the browser.
    analysis_workers: int = Field(default=4, ge=1, le=12)
    # SQLite page cache in MiB (negative cache_size = KiB in SQLite)
    sqlite_cache_mib: int = Field(default=64, ge=8, le=1024)
    http_timeout_seconds: float = 20.0

    def resolved_database_url(self) -> str:
        """Make relative SQLite paths relative to the repo root, not the CWD."""
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            raw = self.database_url[len(prefix):]
            if raw and raw != ":memory:" and not Path(raw).is_absolute():
                path = REPO_ROOT / raw
                path.parent.mkdir(parents=True, exist_ok=True)
                return f"{prefix}{path.as_posix()}"
        return self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
