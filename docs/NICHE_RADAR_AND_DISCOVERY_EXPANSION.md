# Niche Radar and discovery expansion (Stage 2 specification)

The owner's specification, saved word for word as he sent it on 17 Dec 2026: Part 1 at 23:49 PKT, Part 2 at 00:36 PKT (18 Dec). Both parts together are the approved Stage 2 scope.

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

# YT Intelligence — Stage 2 Implementation Specification
## Part 2 of 2: Research Integration, Automation, Validation and Future Roadmap

Append this complete specification to Part 1 in:

`docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md`

Both parts together constitute the approved Stage 2 implementation scope.

### 11. Detailed niche intelligence pages

Implement comprehensive research pages for individual niches and sub-niches.

Each page should contain, where available:

- Niche overview.
- Content angle.
- Sub-niche exploration.
- Research date.
- Research methodology.
- Source evidence.
- Relevant channel examples.
- Recently created channels.
- Recently active channels.
- Popular individual videos.
- Available raw channel statistics.
- Available raw video statistics.
- Keyword suggestions.
- Content opportunities.
- Video ideas.
- Creative references.
- Language filters.
- Country filters.
- Research limitations.
- Missing or unavailable information.

Provide one-click actions to:

- Research a channel.
- Research a video.
- Add a competitor.
- Add a creative reference.
- Exclude an irrelevant channel.
- Restore an excluded channel.
- Save research.
- Open Video Lab.
- Explore related keywords.
- Generate content ideas.
- Create a research brief.

Reuse existing Research Groups, shared research context, Keyword Suggestions, Video Lab, Next-Level Ideas, Content Opportunities and feedback services.

Do not create disconnected modules.

### 12. Advanced channel discovery tables

Build or improve channel discovery tables.

Display permitted available fields:

- Channel name.
- Channel avatar.
- Channel handle.
- Direct YouTube link.
- Subscriber count.
- Total channel views.
- Public video count.
- Actual channel creation date.
- Earliest observed public upload date.
- Latest observed upload date.
- Relevant video examples.
- Available language metadata.
- Available country metadata.
- Discovery date.
- Last refresh date.
- User review status.

Support:

- Channel name search.
- Handle search.
- Available video title search.
- Combined filters.
- Numeric ranges.
- Date ranges.
- Sorting.
- Pagination.
- Clear filters.
- Useful empty states.
- Responsive desktop and mobile layouts.

Preserve exact raw statistics where available.

Do not substitute missing, hidden or unavailable statistics with zero.

Clearly indicate unavailable subscriber counts and incomplete channel history.

Allow users to open the original channel and video directly.

### 13. Niche-specific Video Lab

Expand the existing Video Lab rather than building another video discovery system.

Allow every niche and sub-niche to open its own relevant video research results.

Support:

- 24-hour publication window.
- 7-day publication window.
- 14-day publication window.
- 30-day publication window.
- Custom publication ranges within applicable retention rules.
- Sorting by available raw video views.
- Publication date.
- Relevant channel.
- Video duration.
- Available language.
- Video thumbnails.
- Original video titles.
- Direct YouTube links.

Clearly distinguish a video's publication date from its statistics collection date.

Do not describe current lifetime views as views gained during the selected publication window.

Integrate:

- Keyword suggestions.
- Content opportunities.
- Next-Level Ideas.
- Creative References.
- Saved research.
- Channel feedback.

Ensure irrelevant channels are excluded consistently from all connected research surfaces.

### 14. Intelligent keyword and content opportunity integration

Reuse the completed keyword suggestions functionality.

Extend it to support niche-specific, sub-niche-specific and multilingual research contexts.

Support:

- Observed keywords from permitted available source metadata.
- Clearly labeled generated suggestions.
- Relevant long-tail phrases.
- Original-language keywords.
- User-approved translated variations.
- Related topic exploration.
- Evidence links.
- Click-to-research actions.
- Saved keyword lists.
- Not relevant feedback.
- Show again functionality.

Avoid:

- Duplicate suggestions.
- Generic low-value suggestions.
- Cross-niche contamination.
- Unsupported search-volume estimates.
- Fabricated keyword difficulty.
- Fabricated competition metrics.

Improve existing Content Opportunities and Next-Level Ideas to use the selected niche, language, market, research group and available evidence.

Provide useful rules-based suggestions without requiring paid Claude calls.

Clearly distinguish observed evidence from editorial ideas and AI-generated suggestions.

### 15. Creative intelligence research

Implement useful research-related creative reference features now.

Do not implement video production yet.

Allow creators to explore and save:

- Relevant video titles.
- Thumbnail references.
- Content formats.
- Video duration examples.
- Storytelling approaches.
- Hook ideas.
- Presentation styles.
- Editing style references.
- Animation references.
- Educational formats.
- Documentary formats.
- Listicle formats.

Use publicly accessible, legally permitted evidence.

Do not claim to know private competitor CTR, retention, revenue, audience demographics or monetization status.

Allow users to save creative references for future production projects.

Research-related creative references are Stage 2 functionality.

Actual template rendering, video generation, editing automation and production workflows are future functionality.

### 16. Evidence transparency and market assessment

Every research page must clearly distinguish:

- Source-verified data.
- User-provided information.
- Editorial suggestions.
- Generated suggestions.
- Permitted estimates, if applicable.
- Unavailable information.
- Pending research.
- Stale data.

Provide source links and collection timestamps.

Show research methodology and limitations where useful.

Support qualitative research assessments based on legitimate available evidence.

Do not fabricate:

- Search volume.
- Keyword difficulty.
- Numerical competition scores.
- Competitor revenue.
- Growth rates.
- Market demand.
- Audience size.
- Audience demographics.
- Guaranteed niche profitability.

Do not present editorial judgments as measured statistics.

If a useful competitor feature cannot be implemented under our current policy restrictions, document it as blocked and explain the approval required.

### 17. Automatic research refresh and proactive discovery

Improve the existing scheduled research architecture.

The application should be capable of discovering new relevant channels and videos over time without requiring creators to repeat every search manually.

Support:

- Configurable research groups.
- Configurable niche seed queries.
- Configurable language preferences.
- Configurable country preferences.
- Daily or weekly research schedules.
- Quota-aware execution.
- Incremental channel discovery.
- Existing channel metadata refresh.
- Relevant video discovery.
- Duplicate prevention.
- Newly discovered channel review.
- Retry limits.
- Failure recovery.
- Research run history.
- Research freshness indicators.
- Retention enforcement.
- Backup safety.

Reuse the existing scheduler and daily research services where possible.

Implement and test scheduling functionality without activating Windows Task Scheduler.

Do not activate scheduled live research, consume unapproved live API quota or modify production data without explicit approval.

Preserve the existing 30-day retention requirements.

### 18. API quota and performance optimization

Investigate the most efficient policy-compliant YouTube Data API workflow.

Evaluate:

- Search endpoint costs.
- Channel metadata batching.
- Video metadata batching.
- Upload playlist retrieval.
- Pagination.
- Incremental refresh.
- Duplicate request prevention.
- Existing permitted caching.
- Query reuse.
- Quota estimation.
- Failure handling.
- Rate limiting.

Do not assume every language and niche must be searched on every research run.

Prioritize user-selected niches, configured schedules and relevant seed queries.

Avoid uncontrolled discovery loops.

Provide estimated quota consumption before expensive research operations.

Reuse existing quota tracking and research infrastructure.

Evaluate database indexes, SQLite FTS5 and existing query performance before introducing additional infrastructure.

### 19. AI cost control

Preserve our existing AI FinOps architecture.

- Haiku-first routing.
- Sonnet for approved complex research briefs.
- Opus disabled.
- Existing $5 daily budget.
- Existing $20 monthly budget.
- Per-task token limits.
- Usage reporting.
- Budget alerts.
- No silent model escalation.
- No uncontrolled retries.
- No duplicate paid generation.

Provide useful rules-based functionality without paid AI.

Do not enable paid translation, additional AI providers or expensive models without approval.

Keep paid AI disabled during competitor audits and ordinary development testing.

### 20. Non-technical creator experience

The application must be usable by a creator who has no knowledge of programming, APIs, databases or terminal commands.

Provide clear starting options:

- Explore new niches.
- Discover new YouTube channels.
- Find recently created channels.
- Explore international markets.
- Research my existing channel.
- Research a competitor.
- Research a keyword.
- Research a video title.
- Find content opportunities.
- Explore relevant videos.

Support both zero-input category exploration and the existing one-input research workflow.

Use:

- Clear navigation.
- Meaningful filters.
- Helpful empty states.
- Guided onboarding.
- Progress indicators.
- Clear errors.
- Understandable research limitations.
- Consistent terminology.
- Light and dark themes.
- Desktop responsiveness.
- Mobile responsiveness.

Avoid exposing unnecessary technical settings, database paths, credentials or developer debugging information to regular users.

Preserve tester-mode security and read-only restrictions.

### 21. MCP and Claude skill integration

Extend existing MCP tools and the youtube-niche-research-expert skill to support approved Stage 2 capabilities.

Evaluate tools for:

- Listing available niches.
- Exploring a niche.
- Exploring a sub-niche.
- Discovering relevant channels.
- Applying raw-data channel filters.
- Selecting research languages.
- Selecting search regions.
- Exploring niche-specific videos.
- Retrieving keyword suggestions.
- Retrieving source evidence.
- Retrieving saved research.
- Checking research freshness.

Reuse existing research_from_input and shared research context.

Do not duplicate equivalent tools.

Maintain clear input validation, group separation, ownership protection, policy enforcement and quota safeguards.

Update skill documentation and add appropriate MCP tests.

### 22. YouTube API policy and data safety

Verify current official YouTube API policies before implementing new processing or storage.

Preserve existing restrictions.

Do not enable:

- Stored embeddings.
- Unapproved derived metrics.
- Unapproved automated cross-channel classifications.
- Unapproved semantic clustering.
- Estimated competitor revenue.
- Fabricated search volume.
- Fabricated competition scores.
- Unapproved growth or breakout scores.
- Unauthorized audience analytics.

Do not bypass restrictions through scraping, another API, a local model or an external service.

Keep restricted functionality disabled until required approval is obtained.

Preserve:

- Existing 30-day retention.
- Database migration approval.
- Production database safety.
- Backup safety.
- Ownership protections.
- Research group separation.
- Credential protection.
- Tester-mode security.

No production database modifications without explicit approval.

Any required migration must be documented and tested on a disposable database first.

### 23. Testing requirements

For every implemented feature, add appropriate:

- Unit tests.
- Integration tests.
- Regression tests.
- Database safety tests.
- Relevance tests.
- Multilingual search tests.
- Unicode tests.
- Right-to-left rendering tests.
- Language and country filter tests.
- Missing metadata tests.
- Duplicate prevention tests.
- Group separation tests.
- Ownership protection tests.
- Feedback persistence tests.
- Quota enforcement tests.
- Retention tests.
- Privacy tests.
- MCP tests.
- Desktop browser E2E tests.
- Mobile browser E2E tests.
- Tester-mode security tests.

Test realistic scenarios involving:

- Technology.
- History.
- Documentary.
- Business.
- Firearms and survival.
- English-language channels.
- Spanish-language channels.
- German-language channels.
- Arabic-language content.
- Ambiguous keywords.
- Misspelled keywords.
- Mixed-language metadata.
- Unknown languages.
- Missing subscriber counts.
- Empty results.
- Duplicate channels.
- Irrelevant channels.

Use synthetic fixtures and demo databases for automated tests.

Do not confuse fixture-based results with live research evidence.

Run the full regression suite on Python 3.12 and 3.13.

Provide exact Windows verification commands after each meaningful milestone.

Distinguish:

1. Mocked tests.
2. Integration tests.
3. Real browser tests.
4. Live YouTube API validation.
5. Actual non-technical creator acceptance testing.

Successful tests and page loads alone do not prove that discovery results are useful or relevant.

Prepare a separate live research validation plan requiring explicit quota approval.

### 24. Future video production integration — documentation only

Record all useful Utube Radar editing-template concepts for future development.

Investigate publicly demonstrated concepts including:

- Stick-figure storytelling.
- Investigative case files.
- Source cards.
- Animated route maps.
- Historical archive reels.
- Animated numbers.
- Countdown and level-based videos.
- Engineering blueprints.
- Animated data charts.
- Cinematic gallery styles.
- Animated word-by-word captions.

Verify the actual public template catalog and document any differences.

Future Template Studio should contain original:

- Claude skills.
- Reusable scene libraries.
- Animation presets.
- Transition presets.
- Typography configurations.
- Sound design rules.
- Caption configurations.
- Style references.
- Preview projects.
- Quality checks.

Also document future integration of our existing video production and long-form automation workflow into YT Intelligence.

Future production capabilities include:

- Script generation.
- Research and factual verification.
- Voiceover generation and import.
- Whisper alignment.
- Storyboard generation.
- Visual sourcing.
- B-roll matching.
- Template selection.
- Original animations.
- Automated editing.
- Multilingual production.
- Thumbnail creation.
- Audio mastering.
- Rendering.
- Quality assurance.
- Final video export.

Investigate Remotion, React, FFmpeg, SVG and other suitable technologies during the future production phase.

Do not assume Utube Radar uses these technologies without verification.

Do not rebuild our existing production workflow unnecessarily.

Do not implement Template Studio, video creation, automated editing or rendering during Stage 2.

### 25. Development milestones

Organize Stage 2 into logical implementation milestones:

Milestone A:
Competitor feature inventory and existing architecture gap analysis.

Milestone B:
Global Niche Radar, category library and sub-niche exploration.

Milestone C:
Proactive channel discovery and raw-data breakout exploration.

Milestone D:
Multilingual discovery and international market research.

Milestone E:
Detailed niche pages, channel tables and Video Lab integration.

Milestone F:
Keyword suggestions, content opportunities and creative research integration.

Milestone G:
Automatic refresh, quota optimization, MCP tools and skill integration.

Milestone H:
Full regression testing, Windows browser validation and release-readiness audit.

Milestone I:
Approved live research quality validation and non-technical creator acceptance testing.

Refine milestone ordering based on actual repository dependencies.

Do not unnecessarily delay independent implementation tasks.

### 26. Required deliverables

Maintain the complete development tracker:

`docs/NICHE_RADAR_AND_DISCOVERY_EXPANSION.md`

Include:

- Competitor feature inventory.
- Source URLs.
- Verification dates.
- Confirmed versus inferred functionality.
- Existing implementation mapping.
- Missing functionality.
- Proposed algorithms.
- Proposed libraries.
- Repository and license findings.
- Implementation milestones.
- Database changes.
- API changes.
- UI changes.
- Policy implications.
- API quota implications.
- AI cost implications.
- Risks and blockers.
- Acceptance criteria.
- Test results.
- Windows verification commands.
- Live validation status.
- Future production roadmap.

Classify every requirement as:

- Implemented.
- Independently verified.
- Partially implemented.
- Pending.
- Blocked.
- Deferred.
- Future development.

Do not mark a requirement complete based only on a written plan.

### 27. Final execution rules

Complete Stage 1 first.

Then implement all approved, actionable and policy-compliant Stage 2 research requirements.

Commit and push tested implementation changes to claude/phase-a.

Keep the existing unapproved audit report uncommitted.

Do not:

- Modify production data without approval.
- Make unapproved paid AI calls.
- Consume unapproved live API quota.
- Enable Opus.
- Enable stored embeddings.
- Enable restricted derived metrics.
- Deploy Ngrok without approval.
- Activate Task Scheduler without approval.
- Start future video production implementation.

Continue autonomously within the approved code and testing scope.

Ask only when a genuine blocker, access restriction, policy approval, production data change, paid operation, live quota consumption or deployment requires my decision.

Our objective is to make YT Intelligence a comprehensive, proactive, multilingual research platform that allows a completely non-technical YouTube creator to discover relevant niches, new channels, international opportunities, videos, keywords and original content ideas through one integrated application.

Future video production and long-form automation will be integrated into the same platform after the research system is complete and verified.

This concludes Part 2 of 2.

Confirm that both parts have been saved in the development tracker, then continue Stage 1 without interruption. Automatically begin Stage 2 after completing the actionable Stage 1 findings.
