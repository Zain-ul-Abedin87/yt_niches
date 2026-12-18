"""Environment-based configuration. Secrets come from env vars / .env only."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_file() -> Path | None:
    """The .env file to read. YTI_ENV_FILE picks another file; set it to an empty value to read none.
    The test suite sets it empty so the owner's own .env (AI switches, budgets) can't change what a test sees."""
    override = os.environ.get("YTI_ENV_FILE")
    if override is None:
        return REPO_ROOT / ".env"
    return Path(override) if override.strip() else None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="YTI_", env_file=_env_file(), extra="ignore"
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
    # Off: a database with data is never migrated at startup; `init-db --apply` does it (backup first).
    auto_migrate: bool = False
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
    # Largest MCP answer in bytes (about 4 bytes a token, so 32,000 is roughly 8-10K tokens of Claude's
    # context). A list answer that is too big comes back cut to fit, with next_offset to get the rest.
    mcp_max_response_bytes: int = Field(default=32_000, ge=4_000, le=120_000)
    # Per-tool limits, JSON in .env, e.g. YTI_MCP_TOOL_BYTE_LIMITS={"get_research_workflow": 64000}.
    # Never above 120,000.
    mcp_tool_byte_limits: dict[str, int] = Field(default_factory=dict)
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
    # Interactive tester copy (docs/TESTER_ACCESS.md): testers may also save their own local research (ideas,
    # notes, keyword lists and evidence, channel formats and tags). Only on a copy with no YouTube key, no AI
    # key and no automation; the server refuses tester access otherwise. Quota, AI and admin paths stay closed.
    tester_can_save: bool = False
    tester_name: str = ""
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

    # ---- AI Research Assistant (dashboard page /assistant; docs/AI_ASSISTANT.md) ---------------
    # Off by default. While False nothing is sent to any AI provider; the page builds briefs with
    # fixed rules from your own stored data instead. Separate from llm_enabled (the local Qwen model,
    # which stays off and untouched).
    ai_assistant_enabled: bool = False
    # "anthropic" (Claude API) or "rules" (no AI: fixed templates and your stored evidence).
    ai_provider: str = "rules"
    # Your Anthropic API key. Put it in .env yourself as YTI_ANTHROPIC_API_KEY=...; never in chat,
    # code or Git. Read on the server only; never shown on a page, in a log or in an export.
    anthropic_api_key: str = Field(default="", repr=False)
    # Model routing (docs/AI_ASSISTANT.md "Which model"): each task has a tier; the cheapest tier that
    # does the job is used. Premium is never used unless ai_allow_premium is true AND today's and this
    # month's budget can cover its worst case. Prices are in services/ai_finops.py (PRICES, versioned).
    ai_model_economy: str = "claude-haiku-5-5"
    ai_model_standard: str = "claude-sonnet-5-5"
    ai_model_premium: str = "claude-opus-5-5"
    ai_allow_premium: bool = False
    # Optional per-task tier override, JSON in .env, e.g. YTI_AI_TASK_TIERS={"brief": "economy"}. Change a
    # task to a cheaper tier only after a benchmark on your own briefs shows it still passes the checks.
    ai_task_tiers: dict[str, str] = Field(default_factory=dict)
    # Before a paid call, ask Anthropic's free count_tokens endpoint for the real input size (one extra,
    # free request with its own rate limit). If it fails, the high-side estimate below is used.
    ai_count_tokens: bool = True
    # Reasoning effort per tier (low | medium | high). Haiku does simple work at low effort; Sonnet at medium.
    # Higher effort means more thinking tokens, which are billed as output and count against the output limit.
    ai_effort_economy: str = "low"
    ai_effort_standard: str = "medium"
    ai_effort_premium: str = "medium"
    # Token limits per task size (ai_finops.TASKS gives each task its size). Output includes thinking tokens.
    # Starting limits from the owner's 17 Dec directive; change them here or on the AI settings page.
    ai_simple_input_tokens: int = Field(default=1500, ge=200, le=50000)
    ai_simple_output_tokens: int = Field(default=500, ge=100, le=32000)
    ai_standard_input_tokens: int = Field(default=3000, ge=200, le=50000)
    ai_standard_output_tokens: int = Field(default=1200, ge=100, le=32000)
    ai_advanced_input_tokens: int = Field(default=6000, ge=200, le=50000)
    ai_advanced_output_tokens: int = Field(default=2500, ge=100, le=32000)
    # Hard ceilings over every task and over the AI settings page (tokens estimated at 3 characters each, on
    # the high side). Longer context is trimmed list by list; if it still doesn't fit, nothing is sent.
    ai_max_input_tokens: int = Field(default=6000, ge=1000, le=50000)
    ai_max_output_tokens: int = Field(default=6000, ge=1000, le=32000)
    ai_timeout_seconds: float = Field(default=120.0, ge=10, le=600)
    ai_max_retries: int = Field(default=2, ge=0, le=5)
    # Spending limits in US dollars, from token counts the API reports and the prices below.
    # A request that could pass a limit is refused before it is sent. The AI settings page can lower these
    # but never raise them above the values here; nothing raises them automatically.
    ai_daily_limit_usd: float = Field(default=5.0, ge=0, le=100)
    ai_monthly_limit_usd: float = Field(default=20.0, ge=0, le=1000)
    # Show a warning on the AI pages once today's or this month's spend reaches this share of its limit.
    ai_budget_alert_percent: int = Field(default=80, ge=1, le=100)
    # At most this many AI requests at once; a second one waits its turn or uses the rules.
    ai_max_concurrent: int = Field(default=1, ge=1, le=10)
    # A checked AI brief is kept this many hours and reused for the same request (0 = off). The key
    # covers group, topic, every word sent, model, prompt version and the data-sharing switch.
    ai_cache_hours: int = Field(default=72, ge=0, le=720)
    # After this many provider errors in a row within ai_breaker_minutes, AI pauses itself for that long.
    ai_breaker_errors: int = Field(default=3, ge=1, le=20)
    ai_breaker_minutes: int = Field(default=15, ge=1, le=1440)
    # YouTube API Services policy: stored YouTube data (titles, channel names, statistics,
    # comments) is NOT sent to an outside AI while this is False. Only your own words go: the
    # topic, group, niche, audience notes and markets you typed. Evidence stays in the app and is
    # attached to the brief locally. Switch on only after you have checked the policy allows it.
    ai_share_youtube_data: bool = False
    # Usage ledger and the pause switch live here (git-ignored, outside the database).
    ai_state_dir: str = "data/ai"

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
