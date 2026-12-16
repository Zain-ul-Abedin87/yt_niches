# Research providers: what is connected, what each one measures, how to get access

Checked on 16 Dec 2026 against Google's own pages (links below). Re-check before you apply; access rules change.

`yti providers` (CLI) and the MCP tool `list_research_providers` show the same list from inside the app.
Neither calls any provider.

## The one rule that matters most

**Google Search demand is not YouTube search demand.** Keyword Planner and the Trends API measure web
searches on Google. A topic can be searched often on Google and rarely on YouTube, or the other way round.
The app labels every source with what it measures and never presents one as the other. It also never
produces a search volume, keyword difficulty, RPM, growth rate or opportunity score of its own.

## Status today

| Source | Measures | Status | Code in the app |
|---|---|---|---|
| YouTube Data API v3 | public channel/video data, search results, comments | connected | yes |
| YouTube Analytics + Reporting (your 3 channels) | your own views, watch time, impressions, CTR | off until you turn it on | yes, behind `YTI_OWN_ANALYTICS_ENABLED` |
| Google Trends API (alpha) | relative Google Search interest | not connected | none (built only after access is granted) |
| Google Trends website | relative interest; has a "YouTube Search" option | manual only | none: you read it, you write an owner note |
| Google Ads API, Keyword Planner | Google Search volume ranges | not connected | none (built only after access is granted) |
| vidIQ (Claude connector) | vidIQ's own estimates | manual only, with your yes per request | none: the app never calls vidIQ |

No speculative connector is written. When access is granted, a connector is written against the documented
interface, behind a flag that is off by default, with mocked tests and then a real check on your PC.

## 1. Google Trends API (alpha): how to apply

Source: https://developers.google.com/search/apis/trends

What the page says (16 Dec 2026):
- Access is by application to an alpha. The "Apply for the alpha" link on that page opens a Google Form.
- Places go first to developers who "know what they want to do" and "can start doing it soon", and who will
  give feedback.
- Data: the last 5 years, daily/weekly/monthly/yearly, countries and sub-regions, many terms at once.
  The page says API data is "not scaled from 0 to 100" like the website, but it is still relative interest,
  not a search count.
- The page does not mention YouTube search data. Do not assume the API has it.

Steps you do yourself:
1. Open https://developers.google.com/search/apis/trends and press "Apply for the alpha".
2. Sign in with the Google account you want to use for this project.
3. Describe the use case in plain words. A suggested text (edit it so it's true for you):
   "A personal research tool for my own three YouTube channels. I want weekly interest for a short list of
   topic phrases I choose, by country (US, GB, DE, AT, CH), to decide which video topics to research further.
   Data stays on my own computer. No resale, no third-party access."
4. Submit. Nothing in the app changes until Google replies.
5. When you get access, tell me. I'll write the connector then, behind a new flag that stays off until you
   test it.

## 2. Google Trends website: the manual YouTube Search workflow (free, today)

1. Open https://trends.google.com/ in your browser and search your phrase.
2. In the search-type menu (it says "Web Search" by default) choose "YouTube Search".
3. Pick the country and time range.
4. Read the chart yourself. If something is worth keeping, record it on the Keyword evidence page (or
   `yti research keyword-add --source-type google_trends_relative ...`) with the Trends link, the country,
   the time range and the date you read it. You can also add an owner note on the topic page
   (kind "observation", with the Trends link as the source). Write what you saw in your own words, e.g.
   "YouTube interest in 'lever action scope' was steadier than 'lever action ammo' over 12 months in the US".
5. Don't copy numbers off the chart as if they were search volume. They are relative values (0-100); if
   you type one, write it as shown, e.g. "62 (relative)". The app keeps Trends rows apart from Keyword
   Planner rows, YouTube search results, your own analytics and third-party estimates, and never adds them
   together. YouTube search results take no figure at all.

The app never scrapes trends.google.com.

## 3. Google Ads API, Keyword Planner: how to get access

Sources:
- https://developers.google.com/google-ads/api/docs/api-policy/access-levels
- https://developers.google.com/google-ads/api/docs/first-call/dev-token (says tokens were sunset 9 Sep 2026)
- https://developers.google.com/ads/blog/posts/2026/02/an-update-on-google-ads-api-developer

What the pages say (16 Dec 2026):
- **Developer tokens from the API Center are gone.** Google's page says developer tokens "were sunset on
  September 9, 2026" and that applications started from the API Center "won't be processed". Sign-up is now
  on the Google Ads API Overview page in Google Cloud Console. A manager account is no longer required to
  start.
- Enabling the API gives Test access (test accounts only). Then you apply for Explorer, then Basic, from the
  same Overview page.
- **Explorer cannot use `KeywordPlanIdeaService`** (keyword planning). It returns
  `DEVELOPER_TOKEN_NOT_APPROVED`. Basic or Standard is needed.
- Brand verification of your Google Cloud project is a prerequisite for applying for Basic.
- Google says unclear applications are rejected, and that review times grew in 2026. It suggests completing
  advertiser verification on at least one Ads account and adding a verified OAuth project number.
- Keyword Planner volumes are Google Search volumes. They are not YouTube volumes.

Steps you do yourself:
1. Have a normal Google Ads account (free to create at ads.google.com; creating one doesn't start any ad).
2. In Google Cloud Console (a new project is cleaner than reusing the YouTube key's project), enable the
   Google Ads API. That gives Test access.
3. Set up the OAuth consent screen (Google Auth Platform) and complete brand verification under
   Google Auth Platform > Branding. This needs a public home page and privacy policy (see `public_site/`
   in this repo and docs/PUBLISHING_PRIVACY_PAGE.md).
4. On the Google Ads API Overview page in that project: apply for Explorer, then, once Explorer shows and
   brand verification is done, expand "Upgrade access level", confirm the next level is Basic and press
   "Apply for access".
5. Use-case text (edit so it's true): "Read-only keyword ideas and historical Google Search volume for topic
   phrases I choose, for research for my own YouTube channels. No campaign changes, no third-party users,
   data stays on my own computer. Explorer access does not allow KeywordPlanIdeaService, which is the only
   service I need."
6. Wait for Google. When Basic is granted, tell me; the connector gets written then, off by default.

Cost: Google charges nothing for the API itself. I won't spend money or create campaigns.

## 4. vidIQ

vidIQ is only used through Claude's vidIQ connector, one request at a time, after you say yes to the
credits. This app never calls vidIQ and never stores vidIQ figures in your database. Its scores are vidIQ's
own estimates, not YouTube or Google data.

## Connector boundary in the code
`backend/app/services/connectors.py` defines what a Trends or Keyword Planner connector must hand back: the
provider, the phrase, a two-letter market, the date, the value exactly as the provider shows it, an https
source link and the kind of figure (relative for Trends, estimated for Keyword Planner). Readings that call
themselves "YouTube search volume" are refused. Both connectors are registered as off, with the reason
("no access ..."), and make no network calls; the Keywords page, `cli providers` and MCP `get_provider_status`
show that reason. A real connector gets written only after Google grants access, against the documented API.

## What stays off regardless

- Derived metrics (growth, averages, ratios): `YTI_DERIVED_METRICS_APPROVED=false` until Google approves.
- Local LLM: `YTI_LLM_ENABLED=false`.
- Comment text over MCP: `YTI_MCP_SHARE_AUDIENCE_QUESTIONS=false`.
