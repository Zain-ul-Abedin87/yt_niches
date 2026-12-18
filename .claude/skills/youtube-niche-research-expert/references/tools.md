# Tools and limits

Read tools that pair well with `research_from_input`:
- `get_research_brief` for one saved topic with evidence IDs.
- `get_content_gaps` for one group's open topics against the owner's uploads.
- `search_public_videos` for stored videos only (no quota).
- `get_competitor_research` for one competitor (owned channels are refused).
- `list_niches`, `explore_niche`, `get_niche_channels`, `get_niche_videos`,
  `get_niche_ideas`, `get_niche_refresh_plan` for the Explore Niches categories. They are
  category views; `get_niche_research` stays the tool for one niche phrase.

`get_niche_refresh_plan` shows each saved search's state and an upper-bound quota
estimate against what is left today. No MCP tool runs those searches: daily and weekly
searches run only through the app's daily job or a Windows task the owner sets up.

Write tools are off unless `YTI_MCP_ALLOW_WRITES=true`. Audience question text is shared
only when the owner turned sharing on.

Budget and models (set in the app, not here):
- Ordinary search and filtering cost nothing: no paid model is called.
- Haiku for simple paid tasks, Sonnet for ideas and briefs, Opus off.
- Daily and monthly limits stop paid requests; alerts show at the warning percent.

Embeddings: the app has a lexical matcher today and a plug-in point
(`backend/app/services/semantic.py`). An embedding backend is used only after it is
registered and derived metrics are approved.
