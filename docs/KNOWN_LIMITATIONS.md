# Known limitations

These are limits of the product as built, not bugs (bugs are in KNOWN_ISSUES.md).

- **No search volume, keyword difficulty, RPM, revenue or demographics.** The YouTube Data API
  doesn't give them. The app shows none and computes none. Keyword evidence is what you type
  from a named source.
- **No growth or difference metrics** (views per day, subscriber change). These are derived
  metrics and need Google's approval (D3: not yet).
- **No Keyword Planner or Trends provider.** Both need approvals you haven't got yet.
- **30-day rule.** YouTube API data older than 30 days is deleted, so history longer than that
  isn't kept.
- **Quota.** YouTube gives 10,000 units a day; the app budgets 9,000 by default and searches
  have their own daily budget. The app stops a step when its
  budget runs out and says so.
- **Own analytics** is off until you sign in for each channel. Impressions and CTR need a
  Reporting API job and appear a day or two later.
- **Proof so far is mostly mocked.** Tests use fake API responses. Your real Windows runs
  proved the test suite, migration, backup, restore-test, export and live check Day 1 on your
  PC. No browser test has run (the browser can't be downloaded in the cloud), and the daily run,
  scheduler, MCP and own analytics haven't run on your PC yet.
- **No claim of trending or virality.** The app shows what stored records show.
- **Phase 4 monitoring is not real time.** Competitor uploads and watched keywords are collected when you press Run
  (with a quota allowance) or when scheduled watching runs, which needs a Windows task you add yourself. A video
  published a minute ago appears after the next collection. Pages show the publish time and the collection time
  separately.
- **Daily Ideas and content gaps are word matching on stored titles.** They can't see an upload that covers a topic
  in other words, and an uncovered topic is a research lead, not proof of demand. The rule-written titles and hooks
  read templated; the "Write with Claude" button opens the existing budgeted page for better wording.
- **Alerts are in-app only.** No e-mail, SMS or push.
