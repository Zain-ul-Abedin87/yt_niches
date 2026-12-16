# Google derived-metrics application: preparation pack

Prepared 2026-12-16 for owner decision D2 (approved: prepare, don't submit). **Nothing has been
submitted.** You submit the form yourself, from your own Google account, when you decide to. Until
Google's written approval is received and checked, `YTI_DERIVED_METRICS_APPROVED` stays `false` and
no derived metric is built or shown (decision D3).

Legend used throughout:
- **[verified]** read on Google's own page (URL given) on 2026-12-15/16;
- **[uncertain]** not stated by Google, or the pages disagree; treat as my reading;
- **[fill in]** something only you can supply.

## 1. Sources

| Ref | Page | What it settles |
|---|---|---|
| P | Developer Policies, https://developers.google.com/youtube/terms/developer-policies | III.E.4 storage (30 days for non-authorized statistics, III.E.4.b–d), III.E.4.h (no derived metrics), III.E.6 (no scraping), III.L (extra rules for audited analytics developers who applied), III.D.3 (quota extension through an audit), III.H (audits) |
| D | Derived metrics and data storage policies, https://developers.google.com/youtube/terms/derived-metrics-policy (last updated 2026-09-14) | the six allowed categories, labelling, 36-month storage, how to accept the amendment |
| GD | Complying with the Developer Policies, https://developers.google.com/youtube/terms/developer-policies-guide | examples of acceptable simple math; derived-metrics permission is requested "through the standard quota extension request"; same form |
| A | Quota and compliance audits, https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits | the Audit and Quota Extension Form, Appeals Form, default quota |
| F | YouTube API Services - Audit and Quota Extension Form, https://support.google.com/youtube/contact/yt_api_form | the form's sections and field labels (read 2026-12-12 to 2026-12-16 as page text, not signed in) |

## 2. What Google says (verified)

- Without approval, API clients must not "access or use API Data to create new or derived data or
  metrics" (P, III.E.4.h). **[verified]**
- Statistics retrieved as non-authorized data may not be stored more than 30 days (P, III.E.4.b).
  **[verified]**
- III.L: the additional policies apply to "audited developers with analytics use cases" who
  explicitly applied for permission "to create additional metrics, store statistical data, or
  both", through the standard quota extension request (P, III.L; GD). **[verified]**
- To accept the amendment, the policy page says to select "Section 5: Use Cases, API Integration,
  and Feature Implementation" then "Analytics & Reporting" in the form linked as "amendment"
  (https://support.google.com/youtube/contact/yt_api_form) (D). **[verified]**
- The live form's Section 5 is titled **"Use Cases and Quota Extension Details"**, not the name the
  policy page uses; "Analytics & Reporting" is one of its use-case options (F). **[verified; the
  naming mismatch is Google's]**
- The amendment text in the form (Section 5, per project, "Required agreement and
  acknowledgement"): III.E.2.a and III.E.4.h are amended to allow derived metrics "for limited
  purposes" on condition you "clearly and prominently label these metrics as generated
  independently by you and not sourced directly from YouTube's API"; III.E.4.b–d are amended to
  allow storing publicly available stats (views, likes, comment counts) for up to 36 calendar
  months, and derived metrics based on them for up to 36 months; "Other data (e.g., video titles,
  creator names, comment text) still must follow the 30-day refresh and deletion policy" (F).
  **[verified]**
- Allowed categories (D): 1 Custom Channel Scores and Ratios (scores from "independently
  calculated averages, sums, or ratios"; the page's example uses average views and "subscriber
  growth rate"); 2 Financial Performance Projections; 3 Content Categorization and Tagging;
  4 Viewer Sentiment Analysis; 5 Gamification and Leaderboards (examples include "36-month
  subscriber growth curves" and a "Top YouTuber by View Growth" leaderboard); 6 Brand Suitability
  and Safety Scoring. **[verified]**
- Violations "may result in API quota reduction or termination of your API access" (D). **[verified]**
- The policy guide lists simple math as acceptable, e.g. "Average daily views in a month" and
  "Number of subscribers gained or lost", while channel "scores" and gamified rankings are not
  acceptable without approval (GD). **[verified]** This overlaps with what we want to ask for. You
  decided (D3) to wait for Google's approval or a written clarification anyway; the application
  can ask for that clarification too (section 9, question 1).
- Default quota: 100 `search.list` calls, 100 `videos.insert` calls, and 10,000 units a day for
  everything else (A). **[verified]**

## 3. Step-by-step submission (you do this; I can't and won't)

1. **Before you open the form**, finish the items marked "needed before submitting" in the
   checklist (section 8), especially a **public** privacy-policy URL (the form asks for one; the
   app's own page is at `http://127.0.0.1:8000/privacy`, which Google can't open).
2. Take the screenshots in section 7 from your own dashboard (no API key or private analytics
   visible).
3. In Google Cloud Console, open the project that holds the API key and copy its **project
   number** (Dashboard → Project info). **[fill in]**
4. Sign in with the Google account that owns that Cloud project, open
   https://support.google.com/youtube/contact/yt_api_form.
5. Fill Sections 1 to 7 with the answers in section 4 below. Where an answer is long, paste it from
   this file.
6. In Section 5 for your project: choose **Analytics & Reporting**, tick both amendment
   checkboxes only if you agree with the text quoted in section 2, choose quota **"No change"**
   (or "Default quota"), and attach the evidence files.
7. Read the Section 7 attestations yourself. One of them says Google may process the submission
   with "automated/LLM-based systems". Only tick what is true.
8. Press **Submit** yourself. Save the confirmation e-mail.
9. Tell me when Google answers. I'll check the reply against this pack before anything is enabled.
   Nothing changes in the app until you set `YTI_DERIVED_METRICS_APPROVED=true` after we both
   read the written approval.

## 4. Answers for each form section

Field labels below are the ones the form showed as page text (F). The form may show more fields
once you're signed in or choose options; I did not see those and have not guessed them.

### Section 1: Request Type
- "Select the reason for your request": the only two options are "Complete a compliance audit to
  request for additional quota" and "Complete a compliance audit to keep current quota (requested
  to complete re-audit)" (F). **[uncertain]** Neither says "derived metrics only". Google's guide
  says derived-metrics permission goes "through the standard quota extension request" (GD), so the
  first option is the closer fit; then ask for "No change" in quota in Section 5 and say in the
  free-text fields that the request is for the derived-metrics amendment, not more quota.

### Section 2: Organization and Contact Information
- "Are you applying": **As an individual user**.
- Full legal name, address, contact e-mails: **[fill in]**. Use the e-mail that owns the Cloud project.
- "Your Organization's Primary Website": **[fill in]** (your YouTube channel URL is acceptable to
  name if you have no website; **[uncertain]** whether reviewers accept it).
- "Category": **Analytics and Business Intelligence** (alternative: Creator Tools and Services).
- "Organization Size / Type": **Independent Developer/Sole Proprietor**.

### Section 3: Business Model and Google Contacts
- "Describe your organization's work as it relates to YouTube":
  > I am an independent YouTube creator. I run three channels of my own: Survival Pulse Zone and
  > The Survival Legacy (outdoor survival and firearms-related education) and FuturesTech
  > (technology). I built a private research tool for my own use that reads public data from the
  > YouTube Data API v3 with an API key, so I can decide what videos to make and track public
  > channels in my two niches.
- "Who is your target audience?":
  > Only me. The tool runs on my own Windows PC and is not offered, sold or shared with anyone.
  > I also use it with an AI assistant (Anthropic's Claude) on the same PC: a local server lets
  > Claude read stored records when I ask it to, so those records are sent to Anthropic as part of
  > my conversation. No other person or company gets access.
- "How does your API Client monetize or generate revenue?":
  > It doesn't. There are no users, ads, subscriptions or sales. It supports my own channels' content
  > decisions.
- Partner manager, Content Owner ID, Google Ads Customer ID: **none** unless you have them **[fill in]**.
- "How did you first learn about the YouTube Data API?": **[fill in]**.

### Section 4: API Client Overview and Access Information
- "API Client Name": **[fill in]** a name without the word "YouTube", e.g. "Creator Research
  Desk" (the form asks whether the name contains "YouTube"; Branding Guidelines restrict it
  **[uncertain]** how strictly for a private tool).
- "Primary Access URL": there is none: the tool only listens on `127.0.0.1` on my PC. Say so.
- "Privacy Policy URL": **[fill in]** a public copy of the app's privacy page (section 8).
- "Is your API Client publicly accessible?": **No**.
- "Demo Account Credentials": not applicable (no accounts, no login). Offer screenshots and a
  screen recording instead; never put a real password here.
- "Special Instructions for Access":
  > Local single-user desktop tool (FastAPI + SQLite on Windows), not reachable from the internet.
  > Screenshots of every page that shows YouTube data are attached; I can send a screen recording or
  > join a screen-share on request.

### Section 5: Use Cases and Quota Extension Details (Project #1)
- "Google Cloud Project Number": **[fill in]**.
- "Use Case Category (or Categories)": **Analytics & Reporting**. (Do not also pick Internal Company
  Tool: there is no company.)
- "Does this API Client require users to sign in with their Google Account (OAuth 2.0)?":
  **No** while own-channel analytics stays off (API key only). **[decide at submission]** The own-channel
  integration is built on claude/phase-a (off by default, read-only scopes `yt-analytics.readonly` and
  `youtube.readonly`, YouTube Analytics API plus Reporting API `channel_reach_basic_a1` for impressions/CTR,
  tokens DPAPI-encrypted outside the database). If you switch it on in the same Cloud project before you
  submit, answer **Yes** and say it is read-only access to your own three channels only.
- Required agreement and acknowledgement: two checkboxes (text in section 2). Tick only if you
  accept them.
- "Expected API Usage Volume": **Fewer than 1,000 requests per day** (the app's own budgets cap it
  at 100 searches and 10,000 units a day; normal days use far fewer requests).
- "REQUIRED EVIDENCE": Privacy Policy Screenshots, Homepage Screenshot, Terms of Service
  Documentation, plus "Dashboard / Feature Screenshots" (shown for Internal Company Tool /
  Analytics & Reporting) (F). See section 7.
- "Quota Details" endpoint checkboxes: `youtube.search.list`, `youtube.channels.list`,
  `youtube.videos.list`, `youtube.playlistItems.list`, `youtube.commentThreads.list`,
  `youtube.channelSections.list`. **[uncertain]** exact checkbox labels; tick the matching ones.
- "What is the total quota you are requesting": **No change**.
- Use-case description (wherever the form gives a free-text box; if none, put it under
  Section 6 "Other Supporting Materials"): paste the **project description** below.

#### Exact project description
> **Purpose.** A private, single-user research tool for my own three YouTube channels (two in
> outdoor survival/firearms education, one in technology). It runs only on my Windows PC
> (FastAPI dashboard on 127.0.0.1, local SQLite database). It is not published, sold or shared,
> and no one else can reach it.
>
> **Data.** Public data from the YouTube Data API v3 with an API key: channels.list, videos.list,
> playlistItems.list, search.list (only searches I type myself), channelSections.list (featured
> channels) and commentThreads.list (top-level comments containing a question mark, stored
> without author names). No scraping, no other data sources mixed into YouTube metrics, no
> redistribution. Today every stored YouTube item is deleted after 30 days and the tool shows raw
> API values only, each with its collection time.
>
> **Use case: Analytics & Reporting.** I want to see how public channels in my two niches develop
> over time so I can decide which videos to make. I'm asking to accept the derived metrics and data
> storage amendment so the tool may (1) keep public statistics (views, likes, comment counts,
> subscriber counts) of the channels and videos I track for longer than 30 days, and (2) compute a
> small set of metrics from them: subscriber and view gains over 7/30/90 days, average views per
> upload, upload cadence, and growth labels for newly found channels, plus an ordering of channels
> within one niche by those gains. Every such metric would be labelled on screen as "calculated by
> this tool, not a YouTube figure" and shown apart from raw API values. Titles, descriptions,
> channel names and comment text would stay under the 30-day rule.
>
> **Users.** Only me. No monetisation, no ads, no other users. One processor: when I ask, my AI
> assistant (Anthropic's Claude, through a local MCP server on my PC) reads stored records, so they are
> sent to Anthropic inside my conversation. Comment text is not sent by default. If derived metrics are
> approved, I will say whether Claude may receive them; until you tell me otherwise, I will keep them out
> of what Claude receives.

### Section 6: Additional Evidence
- "Architecture Diagram": export the diagram below as an image.
- "User Flow Diagrams": the flow below.
- "Other Supporting Materials": this section's metric table (section 5) and data-retention plan
  (section 6) as a PDF.

```
 Owner's Windows PC (nothing else)
 ┌──────────────────────────────────────────────────────────────┐
 │ Task Scheduler (daily)      Browser at http://127.0.0.1:8000 │
 │        │                              │                      │
 │        ▼                              ▼                      │
 │  cli daily ──► Python app (FastAPI) ◄─┘                      │
 │                  │        │                                  │
 │   API key (.env) │        └──► SQLite file (local disk)      │
 │                  ▼              30-day deletion job          │
 └──────────── HTTPS ──► YouTube Data API v3 (public data) ─────┘
 No server, no other users. One optional processor: Claude (Anthropic) via a local MCP
 server, only when the owner registers it; it reads stored records on request.
```

User flow: owner types a search or adds a channel → tool calls the API → raw values stored with
time → owner reviews pages (channel, compare, emerging, topics) → owner decides what to publish.

### Section 7: Attestations
Read and tick yourself (Policy Acknowledgment, Truthfulness Attestation, Data Usage Consent). The
Developer Policies acknowledgement includes a promise to notify YouTube in writing of changes to the
stated use case before using them (F). Adding Google Ads Keyword Planner or Google Trends later
(decision D5) is a change worth reporting if it ever touches YouTube metrics.

## 5. Intended derived metrics (proposed, not built)

Each would be stored and shown in its own place, labelled **"Calculated by this tool, not a
YouTube figure"**, next to (never instead of) the raw API values with their dates. Only channels
the owner tracks; only within one research group (firearms-survival or technology), never across
groups.

| # | Metric | Inputs (raw API values) | Policy category (D) | Notes |
|---|---|---|---|---|
| M1 | Subscriber gain/loss over 7, 30, 90 days | dated `subscriberCount` snapshots | 1 Custom Channel Scores and Ratios | GD also lists "Number of subscribers gained or lost" as simple math; counts are rounded by YouTube to 3 significant figures, so small channels show steps |
| M2 | View gain over 7/30/90 days (channel and video) | dated `viewCount` snapshots | 1 | |
| M3 | Average views per upload (last N uploads) | video `viewCount` | 1 | D names "averages" explicitly |
| M4 | Upload cadence (uploads per week over 90 days) | `publishedAt` of uploads | 1 | needs uploads older than 30 days kept as IDs + dates only **[uncertain]** whether a publish date counts as "other data" |
| M5 | Growth label for newly discovered channels, e.g. "Potential Emerging Channel" when M1 over 30 days passes a threshold the owner sets | M1, `videoCount` | 1 and 3 Content Categorization and Tagging | a tool-made tag, disclosed as the tool's own |
| M6 | Within-group order of tracked channels by M1 or M2 ("top movers this month") | M1, M2 | 5 Gamification and Leaderboards | one group at a time; no public sharing; D warns against harassment/brigading |
| M7 | Long-term charts of raw statistics (up to 36 months) | stored stats | storage amendment (not a metric) | |

Not requested: financial projections (category 2), sentiment (4), brand safety (6), anything about
viewers' protected attributes, CTR/impression estimates, search-volume estimates. (Own-channel
impressions and click-through rate, if I switch that feature on, are the values YouTube's Reporting API
returns for my own channels, shown as returned; the tool does not estimate them for any channel.)

## 6. Data-retention plan

| Data | Today | After approval (proposed) | Basis |
|---|---|---|---|
| Public statistics: views, likes, comment counts, subscriber counts, video counts, with collection time and the channel/video ID | 30 days | up to 36 calendar months (owner may choose shorter, e.g. 24) | amendment (F, D) |
| Derived metrics M1–M6 | not created | up to 36 months, recomputed from stored stats | amendment (F, D) |
| Titles, descriptions, channel names, thumbnails URLs, comment text, search result titles | 30 days | 30 days (unchanged) | amendment keeps III.E.4 30-day rule (F, D) |
| Owner's own notes, profiles, topics, groups | kept | kept (not API data) | |
| Saved research briefs and owner-recorded audience problems | kept: own words plus video/channel IDs, links and collection dates; no titles or figures | same | IDs beyond 30 days: open question 10 |
| Backups | follow the same rules; old backups are cleaned of expired API data | same, by category | P III.E.4 (backups are storage) |
| Own-channel analytics (OAuth, YouTube Analytics + Reporting API; built, off by default) | not collected unless switched on | stored while needed; re-check authorization at least every 30 days; delete on revocation | P III.E.4.b ("Analytics, Reporting, and statistics data", authorized) |

Code work needed after approval (not done): split the 30-day job so that statistic rows survive
while titles/names are blanked; separate tables or columns for derived metrics with a source label.

## 7. Screenshots and documents to attach

Take them from your dashboard with test or real data, cropping out the API key, file paths and
anything private. Name files clearly.

| File | Page | Shows |
|---|---|---|
| 01_privacy.png | `/privacy` | privacy policy text, link to Google Privacy Policy and YouTube ToS (Required: Privacy Policy Screenshots) |
| 02_home.png | `/` and `/start` | homepage (Required: Homepage Screenshot) |
| 03_terms.pdf | — | Terms of Service documentation: there is no own ToS for a single-user tool; attach a one-page note saying so, plus the dashboard footer that links YouTube's Terms of Service (P III.A.1) **[uncertain]** whether this satisfies the field |
| 04_channel.png | `/channels/{id}` of a public competitor | raw figures with collection dates, charts of raw counts |
| 05_compare.png | `/compare` | channels side by side, raw values only |
| 06_emerging.png | `/emerging` | discovered channels with evidence (query, position, date), "Growth Status Unknown" |
| 07_topic.png | `/topics/{id}` and `/topics/gaps` | research use |
| 08_markets.png | `/keywords/markets` | same search in several regions |
| 09_quota.png | `/quota` | daily usage inside the default quota |
| 10_settings.png | `/settings` | derived-metrics switch OFF, 30-day retention |
| 11_groups.png | `/groups` | niches kept apart |
| 12_architecture.png | section 4 diagram | Section 6 |
| 13_metrics_plan.pdf | sections 5 and 6 of this file | Other Supporting Materials |
| (optional) screen recording | a 2-minute walk through the pages above | instead of demo credentials |

## 8. Compliance checklist

Needed before submitting:
- [ ] Public privacy-policy URL with the same text as `/privacy` (where to host it is your
      decision; I haven't published anything). It must link the Google Privacy Policy (P III.A.2).
- [ ] Decide the API Client name (no "YouTube" in it).
- [ ] Screenshots in section 7, no key visible.
- [ ] Re-read the amendment text in the form; it may have changed since 2026-12-16.
- [ ] Decide the OAuth answer (section 4, Section 5).

Already in place (checked in the code, 2026-12-16):
- [x] YouTube ToS and Google Privacy Policy links in the dashboard; privacy page at `/privacy`.
- [x] 30-day deletion of API data, including comments, featured lists and logs; backup clean-up.
- [x] No derived metrics while `YTI_DERIVED_METRICS_APPROVED=false`; doctor warns if it's true.
- [x] Raw values shown with collection time; no ranking by figures in the default views.
- [x] Searches only from the owner's words; no scraping; no undocumented endpoints.
- [x] Single project, single key, single user; quota budgets enforced locally.
- [x] Research groups keep firearms-survival and technology apart.

After approval (before switching the flag on):
- [ ] Written approval saved in `docs/` with its date and scope.
- [ ] Every derived value labelled "calculated by this tool, not a YouTube figure", shown apart
      from raw values (F amendment term 1; D).
- [ ] Retention split as in section 6; titles/names/comment text still 30 days.
- [ ] No mixing with Google Ads / Trends data inside a derived YouTube metric (GD says combining
      sources in metrics is not acceptable **[verified for the non-approved case; uncertain after
      approval]**).
- [ ] Notify YouTube in writing before changing the use case (F Section 7).

## 9. Risks and unknowns

1. **Does a private single-user tool qualify?** The pages speak of "audited developers with
   analytics use cases"; none says a local single-user tool is in or out. **[uncertain]** Ask in
   the description: "If simple gains/averages for my own research are already acceptable under the
   policy guide's examples, please confirm in writing."
2. **No public URL / privacy page / demo login.** The form expects a Primary Access URL, a Privacy
   Policy URL and possibly demo credentials (F). A local tool has none; reviewers may reject or ask
   for more. Mitigation: public privacy page, screenshots, recording.
3. **Request type mismatch.** Section 1 only offers audits for more quota or re-audit; the policy
   page's section name differs from the live form (section 2). **[uncertain]**
4. **Timeline unknown.** The audit page says only that the team will contact you "as soon as
   possible" (A). Nothing says how long a decision takes.
5. **An audit can lead to less, not more.** Google may audit any client (P III.H); violations may
   lead to quota reduction or termination (D, GD). Whether an audit can cut quota without a finding
   is not stated **[uncertain]**. Fix the checklist items first.
6. **Firearms-related niche.** The tool researches firearms/survival channels. That is lawful
   research, but reviewers may look closer; the description says "outdoor survival and
   firearms-related education" honestly.
7. **AI assistant access.** The tool lets Claude (Anthropic) read stored API data through a local
   MCP server for my own research. No Google page addresses this (open question 12 in
   `docs/POLICY_COMPLIANCE.md`). The app's `/privacy` page and the public copy in `public_site/`
   disclose it, and sections 3 and 4 now say it in the form itself, so the application doesn't claim
   "no third-party access" anywhere. Saved research briefs (Claude's own words, evidence kept as IDs
   and links) are kept beyond 30 days; that is the same question as pinned video IDs (question 10).
8. **LLM processing of the submission.** Section 7 asks you to consent to Google processing the
   form with automated/LLM-based systems (F).
9. **Rounded subscriber counts** make M1 coarse for small channels; that's a usefulness risk, not a
   compliance one.
10. **Policy drift.** The derived-metrics page was updated 2026-09-14 (D); re-read it on the day you
    submit.
