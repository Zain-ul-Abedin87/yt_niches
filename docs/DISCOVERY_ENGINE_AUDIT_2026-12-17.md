# Discovery engine: repository reuse, policy and ML-stack decision (17 Dec 2026)

Status words used here: **implemented** = code is in the branch; **verified** = a test or a real run shows it working.
Nothing in this file is a benchmark result. Laptop benchmarks are still to be run on the owner's PC.

## 1. Repository audit (read via public pages; repos 2, 6 and 7 read by shallow git clone on 17 Dec; nothing installed or run)

| # | Repository | Licence | Data source | Classification | Why |
|---|---|---|---|---|---|
| 1 | pandich93/youtube-niche-finder | MIT | Data API v3 + channel RSS | Architecture reference only | Close to our app but PostgreSQL/pgvector/Docker; its outlier/growth/velocity figures are derived metrics we may not show |
| 2 | NesDevr/youtube-content-analyzer | none shown (all rights reserved; no LICENSE file, no licence in package.json) | Data API v3 + public autocomplete suggest endpoint + `youtube-transcript` | Architecture reference only | Read 17 Dec via shallow git clone at c3f3c74. Next.js/Prisma, single-user, localhost only (same stance as ours). No licence, so no code copied. Its "recent-median view ratio" outlier score is a derived metric we may not show. Ideas already matched in our app: quota cost shown before a run, "insufficient data" instead of a fallback number. The suggest endpoint and transcript scraping are undocumented, so not adopted |
| 3 | Jayanng/breakout-finder | none shown (all rights reserved) | Data API v3 | Architecture reference only | No licence, so no code copied. Outlier/breakout scores are derived metrics |
| 4 | springmusk026/Open-Monitor-YT | BSL-1.1 | Firecrawl scraping | Blocked by licensing and policy | Commercial use needs a paid licence; scraping |
| 5 | pauling-ai/youtube-mcp-server | MIT | OAuth Data/Analytics/Reporting + transcript fallback | Already implemented / reference | Our MCP has 41 tools; its transcript fallback uses an undocumented endpoint |
| 6 | cartcodes/youtube-researcher-skill | MIT | yt-dlp (metadata, comments, subtitles) + youtube-transcript-api | Blocked by policy (reference only) | Read 17 Dec via shallow git clone at e052db3. One Python collector writing research.json/brief.md. Every data path goes through yt-dlp scraping, so none of it can be reused. Its "views per hour" is a derived figure. Its brief layout (sources first, then claims) matches what our briefs already do |
| 7 | uphillbill/YTtools | AGPL-3.0 with a paid commercial licence | yt-dlp transcripts + optional browser cookies | Blocked by licensing and policy | Read 17 Dec via shallow git clone at 443ac26. AGPL would force our whole app open on reuse; it scrapes with yt-dlp and can use the owner's browser cookies; its Ask tool stores Ollama embeddings (not approved). Transcript full-text search is not possible for other channels through the official API, so the idea is not adopted |
| 8 | google-api-python-client | Apache-2.0 | official | Already implemented / unnecessary | Our httpx client already works; library is in maintenance mode |
| 9 | sentence-transformers | Apache-2.0 | n/a | Reusable with modifications | Optional extra, off by default (needs PyTorch) |
| 10 | all-MiniLM-L6-v2 | Apache-2.0 | n/a | Unnecessary | English only; our research includes German and other languages |
| 11 | multilingual-e5-small | MIT | n/a | Reusable (later, behind a switch) | ~100 languages, 384 dims, needs "query: "/"passage: " prefixes |
| 12 | BERTopic | MIT | n/a | Reference only | Heavy; no benchmark justifies it yet |
| 13 | hdbscan | BSD-3 | n/a | Unnecessary | scikit-learn has HDBSCAN built in if clustering is ever allowed |
| 14 | KeyBERT | MIT | n/a | Reference only | Needs an embedding model; no release since Feb 2025 |
| 15 | RapidFuzz | MIT | n/a | **Directly reusable (added)** | Small wheel for Windows, no required dependencies |
| 16 | faiss | MIT | n/a | Unnecessary | A few thousand 384-dim vectors fit in plain numpy |
| 17 | yt-dlp | Unlicense (+GPL builds) | scraping/downloading | Blocked by policy | Reference only |
| 18 | youtube-transcript-api | MIT | undocumented endpoint | Blocked by policy | Reference only |

No code was copied from any repository.

## 2. YouTube API policy findings that decide the design

Read from developers.google.com/youtube/terms (Developer Policies updated 2026-11-06; derived-metrics policy 2026-09-14).

- **III.E.4.h**: an app may not "access or use API Data to create new or derived data or metrics" without approval.
  Most conservative reading: a *stored* text embedding of a title or description is derived data. So stored
  embeddings, semantic clustering and auto niche labels across other owners' channels wait for Google approval.
- **III.E.2.a/b**: no aggregating or combining API Data across different content owners. Clustering competitor
  channels into niches falls under this.
- **III.E.4.d**: non-authorized data is kept 30 days at most, then refreshed or deleted. This includes backups.
- **III.E.3.b**: authorized (own-channel) data is shown only to the user who authorized it.
- Policies do not mention embeddings, ML or AI providers by name. Sending titles to Claude is ambiguous; the
  conservative reading allows on-demand processing of public metadata, disclosed in a privacy policy, nothing kept.

Design consequences (implemented as rules, not as code yet unless marked):
1. Layer 2 (deterministic): query-time word and wording matching on stored text. Nothing new is stored and no
   number is shown, so it stays inside the rules. **Implemented** for coverage checks (see §4).
2. Layer 3 (local embeddings): may only run behind `derived_metrics_approved=true`, which stays false. Until then
   the most defensible use is one live search embedded in memory and thrown away. **Not implemented.**
3. Outlier, breakout, growth, views-per-subscriber, revenue and RPM: not built. These need approval.
4. Backups: `YTI_AUTO_PRUNE_BACKUPS` must keep backups 30 days or less. Owner to confirm the value on his PC.

## 3. NexLev and vidIQ: what we can match without restricted data

Allowed to emulate (UX only): one input box that detects channel/keyword/title; long-form/Shorts toggle; range
filter chips with an "applied filters" line; exclude lists with news and music excluded by default; dense result
cards (thumbnail, title, views with date, length, channel strip); a daily ideas feed built from the owner's uploads
with save/dismiss feedback; plain High/Medium/Low bands instead of precise-looking numbers.

Not allowed for us now: outlier score, revenue, RPM, monetization flag, view prediction, growth rate, search volume.
We do not claim the same coverage or accuracy as either product.

## 4. ML stack decision (smallest useful)

1. Now: SQLite FTS5 (built in) + RapidFuzz 4.0.0 (MIT). RapidFuzz is in requirements.txt; if it is missing the
   matcher falls back to Python's difflib so no page breaks.
2. Later, only after approval: sentence-transformers + multilingual-e5-small as an optional extra, vectors in
   SQLite, cosine in numpy, all behind `derived_metrics_approved`.
3. Laptop benchmark (A existing word match, B FTS5 + RapidFuzz, C e5-small, D e5 + clustering, E with Claude):
   to be run on the owner's PC; no numbers are claimed here.

## 5. First change: coverage no longer depends on exact words (implemented, verified by tests)

Before: a topic search showed "none" (a gap) when no own upload contained *every* word. "glock 19 review" was a
gap even with an upload titled "Reviewing the Glock19".

After: three outcomes. Every word present; similar wording ("close" or "partial", shown as a band, never a
number); or "No match found", which now says it doesn't prove the topic is uncovered. Group isolation still holds:
a technology upload never counts for a firearms topic. Applies to /topics/gaps, topic pages, topic compare,
the REST gaps endpoint and the MCP `get_content_gaps` tool.
