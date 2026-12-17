# Niche Radar and discovery expansion (Stage 2 specification)

The owner's specification, saved word for word as he sent it on 17 Dec 2026 (23:49 PKT). Part 2 will be added below when it arrives.

---

# YT Intelligence — Stage 2 Implementation Specification
## Part 1 of 2: Niche Discovery, Channel Discovery and International Research

### 1. Execution instructions

Project: yt_niches

Repository: https://github.com/zain-ul-abedin87/yt_niches

Active branch: claude/phase-a

Save both parts of this specification in:

`docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md`

Continue Stage 1 first:

- Complete F5, F8 and F10.
- Verify F6 and F9.
- Review the remaining three repositories where access is available.
- Re-audit the original master prompt.
- Complete remaining actionable implementation gaps.

Immediately afterward, begin Stage 2 implementation.

Stage 2 research functionality is already approved. Do not ask for additional approval for ordinary code implementation, regression tests, or approved architectural improvements.

Do not merely create a plan and stop.

Video creation, editing templates and long-form video automation are future development only.

### 2. Comprehensive Utube Radar competitor investigation

Primary competitor:

https://utuberadar.com/niches/

Additional reference pages:

- https://utuberadar.com/
- https://utuberadar.com/niches/technology-breakout-channels/
- https://utuberadar.com/about/
- https://utuberadar.com/faq/
- https://utuberadar.com/templates/
- https://utuberadar.com/access/

Inspect every publicly available niche collection and research feature.

Investigate:

- Niche library organization.
- Category navigation.
- Search functionality.
- Category filters.
- Sorting options.
- Niche cards.
- Channel discovery tables.
- Recently launched channel examples.
- Breakout channel selection.
- Subscriber and view filters.
- Video count filters.
- First observed upload dates.
- Top video examples.
- Market overviews.
- Competition assessments.
- Research evidence.
- Research dates and freshness.
- International channels.
- Multilingual content.
- Research methodology.
- Update frequency.
- Channel and video links.
- Editing style recommendations.

Investigate public HTML, JavaScript, documented APIs, legitimate public network requests and available demonstrations where practical.

Also incorporate relevant findings from our previous NexLev and vidIQ competitor research.

For each feature, distinguish:

- Confirmed public functionality.
- Publicly documented functionality.
- Inferred technical implementation.
- Unknown private algorithms.
- Features requiring legitimate paid access.
- Features not yet launched.

Do not assume Utube Radar uses embeddings, machine learning, a particular API provider, or a particular discovery algorithm without evidence.

Do not bypass authentication, payments, access controls or platform restrictions.

The objective is to independently implement useful functionality, not copy proprietary code or branding.

### 3. Existing implementation and gap analysis

Inspect the latest repository before writing new code.

Review:

- Existing discovery services.
- Emerging channel functionality.
- Research Groups.
- Shared research context.
- Keyword suggestions.
- Content Opportunities.
- Video Lab.
- Next-Level Ideas.
- Creative References.
- Channel feedback.
- Saved research.
- Database models.
- API endpoints.
- UI components.
- AI services.
- MCP tools.
- Claude skills.
- Existing tests.

Create a feature-by-feature gap matrix containing:

- Competitor feature.
- Current implementation.
- Missing functionality.
- Partial implementation.
- Existing reusable components.
- Proposed improvements.
- Proposed algorithm.
- Dependencies.
- API quota implications.
- Policy implications.
- Acceptance criteria.
- Verification status.

Avoid duplicate pages, duplicate services, duplicate databases and unnecessary dependencies.

### 4. Global Niche Radar

Implement a beginner-friendly Explore Niches experience.

A user must be able to discover research opportunities without entering a keyword, competitor URL, channel name or video title.

Support ready-to-explore categories and configurable subcategories.

Initial categories should include:

- Technology.
- Artificial intelligence.
- History.
- Documentary.
- Science.
- Education.
- Finance.
- Business.
- Automotive.
- Engineering.
- Health.
- Fitness.
- Entertainment.
- Celebrity.
- True crime.
- Lifestyle.
- Luxury.
- Firearms and survival, subject to applicable policies.
- Nature and plants.
- Geography.
- Travel.
- Gaming.
- Sports.
- Custom user-defined niches.

Do not hardcode the system to these categories.

Allow administrators or authorized users to add, edit, disable and organize niche definitions.

Use editorially maintained or user-defined category definitions where automated classification is not permitted.

Each niche card should provide useful available information:

- Niche name.
- Description.
- Available sub-niches.
- Research status.
- Last research date.
- Available relevant channel examples.
- Available video examples.
- Supported research languages.
- Direct action to explore the niche.

Do not fabricate statistics or populate empty categories with unrelated channels.

If a category has not been researched, clearly display its status and provide a research action.

### 5. Proactive automatic channel discovery

Improve the existing discovery engine so creators do not need to manually provide every competitor or keyword.

Implement a policy-compliant workflow:

Niche selection → Approved seed queries → YouTube discovery → Channel identification → Metadata retrieval → Relevant video retrieval → Deduplication → Relevance checks → User review → Research results.

Support:

- Configurable niche seed queries.
- User-approved keyword variations.
- Multilingual seed queries.
- Official YouTube Data API search.
- Channel ID extraction.
- Channel metadata retrieval.
- Upload playlist inspection.
- Relevant video discovery.
- Channel deduplication.
- Configurable eligibility filters.
- Relevance validation.
- User feedback.
- Incremental discovery.
- Existing channel refresh.

Evaluate reuse of:

- RapidFuzz.
- SQLite FTS5.
- Unicode normalization.
- Phrase matching.
- Existing relevance services.
- Existing discovery filters.

Handle ambiguous search terms, spelling mistakes, alternative spellings, plural forms and irrelevant keyword matches.

Ensure that the earlier amzaon and Glock relevance defects do not regress.

Preserve group separation and owned-channel protections.

Do not store unapproved embeddings or automatically generated cross-channel classifications.

### 6. New and breakout channel exploration

Implement a configurable channel exploration experience using permitted raw-data filters.

Support:

- Actual channel creation date.
- Earliest observed public upload date.
- Latest observed upload date.
- Subscriber count.
- Total channel views.
- Public video count.
- Individual video view count.
- Video publication date.
- Channel discovery date.
- Language metadata.
- Country metadata.
- Research group.
- User review status.

Support date presets:

- Last 7 days.
- Last 14 days.
- Last 30 days.
- Last 60 days.
- Last 90 days.
- Last 180 days.
- Last 365 days.
- Custom date range.

Support configurable minimum and maximum numeric filters.

Example research request:

Find technology channels created within the last 180 days, with fewer than 50 public videos, fewer than 10,000 subscribers and more than 100,000 total channel views.

These are configurable raw-data conditions, not a calculated breakout score.

Clearly distinguish:

- Actual channel creation date.
- Earliest observed public upload date.
- Date our application first discovered the channel.
- Latest available statistics collection date.

Do not claim that the earliest accessible upload is necessarily the first video ever published.

Do not introduce unapproved growth rates, monthly view estimates, median view metrics, views-to-subscriber ratios, outlier scores or breakout scores.

Any restricted metric must remain disabled pending required policy approval.

Provide useful raw-data sorting and direct links to original channels and videos.

### 7. Multilingual research and international discovery

This is a mandatory Stage 2 feature, not future work.

Evaluate and support international research across languages including:

- English.
- Spanish.
- German.
- French.
- Italian.
- Portuguese.
- Dutch.
- Polish.
- Czech.
- Russian.
- Ukrainian.
- Arabic.
- Turkish.
- Hindi.
- Urdu.
- Indonesian.
- Japanese.
- Korean.
- Chinese.

Allow additional languages through configuration.

Requirements:

- Discover channels in multiple languages.
- Discover videos in multiple languages.
- Search using original-language keywords.
- Support user-approved translated search queries.
- Preserve original channel names.
- Preserve original video titles and descriptions.
- Support optional translations where permitted.
- Support language-specific keyword suggestions.
- Select one or multiple languages.
- Include or exclude specific languages.
- Provide independent country and region filters.
- Handle Unicode and accented characters.
- Handle transliteration.
- Support right-to-left text.
- Handle mixed-language content.
- Provide an unknown-language state.
- Prevent translated keywords from introducing unrelated results.
- Preserve research group separation.

Investigate official YouTube API language and region parameters and their actual limitations.

Do not treat a search language preference as proof of a video's actual language.

Distinguish:

1. Video content language.
2. Available metadata language.
3. Channel country metadata.
4. Search region.
5. User-selected target market.
6. Actual audience geography, only when authorized data exists.

Never infer actual competitor audience demographics from language or country metadata.

Evaluate suitable language detection and translation libraries, including local options, based on:

- Accuracy.
- License.
- Hardware requirements.
- Memory usage.
- Processing cost.
- API policy implications.
- Data storage restrictions.

Do not enable new paid translation APIs without approval.

Do not persist automatically generated classifications or other derived API data unless the intended processing and storage are permitted.

### 8. International market exploration

Allow a creator to explore research by selected target language and market.

Examples:

- Technology channels in English.
- Technology channels in German.
- Documentary channels in Spanish.
- Business channels in French.
- Educational channels in Arabic.
- Engineering channels in Portuguese.

Support independent market and language selection.

Provide relevant channel examples, videos, keyword variations and content ideas where supported by evidence.

Allow users to compare available raw-data research results across languages without inventing market demand, audience size, competition scores or revenue estimates.

Clearly label editorial market suggestions as suggestions rather than measured audience demand.

### 9. Sub-niche discovery and exploration

Allow users to explore specific topics within broad categories.

For example, Technology may contain:

- Artificial intelligence.
- Consumer electronics.
- Robotics.
- Industrial manufacturing.
- Engineering.
- Aviation.
- Energy innovation.
- Future technology.
- Smartphones.
- Computer hardware.

Support configurable sub-niche definitions, descriptions and approved seed queries.

Allow users to explore a sub-niche directly without manually rebuilding the research query.

Show relevant channels, videos, keyword suggestions and research opportunities.

Do not automatically persist unapproved semantic clusters or derived classifications.

Use existing research context and group isolation.

### 10. Stage 2 Part 1 acceptance criteria

Part 1 is not complete until:

- A new user can explore niches without entering a keyword.
- A user can select a niche and discover relevant channel examples.
- A user can explore recently created channels using raw-data filters.
- Channel creation dates and observed upload dates are clearly distinguished.
- Multiple languages can be selected independently of country.
- Original-language metadata is preserved.
- Unknown metadata is handled correctly.
- Duplicate channels are prevented.
- Irrelevant results can be excluded.
- Owned channels remain protected.
- Research groups remain isolated.
- Empty categories do not contain fabricated results.
- Existing functionality continues to work.
- Restricted derived metrics and stored embeddings remain disabled.

Save this complete Part 1 in the development tracker.

Part 2 contains detailed research pages, Video Lab integration, automatic refresh, evidence requirements, testing, policy restrictions and final deliverables.

Continue Stage 1 while receiving Part 2.

---

## Part 2 of 2

Not received yet.
