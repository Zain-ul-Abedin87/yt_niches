# Bugs A, B and C from the 16 Dec 2026 audit of 61b654f

All three were reproduced first. `backend/tests/test_opportunity_evidence.py` has 15 tests, and all 15
failed on 61b654f before the fix (`DID NOT RAISE`, `'supported' == 'hypothesis'`, `KeyError:
'unresolved_evidence'`, CLI exit 0, MCP call accepted). After the fix they pass. These are mocked tests
(fake YouTube client, test database). They prove the rules, not live behaviour on your PC.

## Bug A: invented evidence was labelled "supported"

**Cause.** `_evidence_refs` only checked that `kind` and `ref` were present. `opportunity_support`
counted any ref with an audience kind. `{"kind": "audience_question", "ref": "Q999999"}` with every field
filled therefore read as "supported".

**Fix.** `intelligence.resolve_evidence_ref` checks every ref against what this database holds:

| Ref | Resolves when |
|---|---|
| Brief ID (`Q1`, `V2`, `C1`, `P1`, `A1`, `G1`, `S1`, `N1`) | The opportunity links a saved brief (`saved_brief_id`) that cites that ID, and the letter fits the kind (Q is a question, V a video, and so on). YouTube-data IDs (V, P, C, Q, G) stop counting after 30 days, or once the retention pass has expired the brief. |
| `audience_question` / `question` / `comment` number | The question is stored. Questions are API data, so this lapses when retention deletes them. |
| `audience_problem` / `problem` number | A note of kind `audience_problem` exists. |
| `keyword_evidence` / `keyword` number | The keyword evidence row exists. |
| `own_analytics` number | The row exists and belongs to one of your own channels. |
| `video` | A stored video, by YouTube ID or number. |
| `competitor` / `channel` / `pinned` | A stored channel, by YouTube ID, handle or number. Your own channels are refused as `competitor`. |
| `gap`, `word_match_gap`, `search`, `note` | Accepted as context only. They never count as support. |

The checks run at three points:
- **Create and update** refuse any ref that doesn't resolve, and name it with the reason.
- **Read** recomputes the label every time. Refs that stopped resolving (older rows, imports, the 30-day
  rule) appear under `support.unresolved_evidence` and count for nothing, so the label falls to
  "hypothesis". The Opportunities page lists each one under the label.
- **Hypotheses** still save. An opportunity citing only a video or a competitor is stored and labelled
  "hypothesis".

## Bug B: links across research groups

An opportunity with a group now refuses each of these when it belongs to another group:
- a topic, including a `topic_id` that doesn't exist, which was not checked at all before;
- an audience problem note, judged by its topic's group;
- keyword evidence;
- an audience question, judged by its video's channel links and the groups of the saved searches that
  found it;
- a video or a channel.

Saved briefs were already checked. Records with no group fit every group.

An ungrouped ("global") opportunity is ungrouped research, so it may cite records from any group. That
matches the existing global niche research. Say if you want global opportunities restricted as well.

Entry points covered by tests: the service functions, MCP `propose_opportunity`, the CLI
`research opportunity-add`, import, and the Opportunities page. The dashboard has no form for creating
opportunities, so it only reads them.

## Bug C: raw figures in `audience_problem`

On create, the figure check now covers `audience_problem`, including text taken from a linked note. Update
already covered it, and now has a test.

Import skips any opportunity whose text fields quote YouTube figures and adds a warning. Before, import ran
no figure check at all.

## Import changes

- Record numbers in an export (`"ref": "7"`) name rows in the database the file came from, not this one. On
  import they are marked `imported` and never count as support. YouTube IDs and brief IDs still carry over.
- An imported opportunity whose audience problem note belongs to another group here is imported without
  the note link, with a warning. The topic link already worked this way.

## Existing tests changed, and why

These tests used refs that name nothing, which is exactly what Bug A allowed:
- `test_master_milestone1.py` and `test_intelligence.py`: `"Q1"` with no saved brief is now `"1"`, the
  stored question.
- `"C1"` is now the stored competitor `GUN`.
- `keyword_evidence "3"` is now a keyword evidence row the test records.
- The technology opportunity's `"Q9"` is now the technology channel's stored video.

No assertion was weakened. Each test still checks the same rule.
