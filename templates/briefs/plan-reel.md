# Brief: one reel, end to end (index)

Input: `reels/<rid>/words.md` (every token of the reel's segments, in NARRATIVE order, with `~` context lines around
each segment), the skeleton `reels/<rid>/plan.json` from `rf reels`, `docs/CAPABILITIES.md` (every style pack,
component, join, cover template and icon you can use), and `rf words` / `rf search` for any other part of the video.
Output: a complete `plan.json` that `rf check` accepts. A reel is data for the shared builder: never write per-reel code.
The worked example is the abridged plan in `SKILL.md` (Plan format).

The test for every decision: would an experienced strategist, editor and motion designer have made it for THIS reel?

V3 splits a reel's decisions between three agents, each with its own brief and artifact (agents/*.md):

| decisions | agent | brief | artifact |
|---|---|---|---|
| story, segments, roles, hooks, editorial, spelling fixes | content strategist | `reel-narrative.md` | reel-plan |
| style, beats, joins, framing, caption styling, sound, assets | creative director | `visual-direction.md` | visual-plan + asset-requests |
| titles, cover, caption | publishing designer | `packaging.md` | publishing-plan |

`rf compose` merges them into `plan.json` (the render input; the worked example below is in that merged form). Then:

## Check, review, prepare

`rf check <slug> <rid>` must say OK (read its warnings). Then `rf packet <slug> <rid>` and an INDEPENDENT reviewer
(a fresh Opus subagent with templates/briefs/critique.md; never you) writes `review.draft.json`; `rf review <slug> <rid>`
scores it. `strong` -> `rf prepare` (a Sonnet runner). `revise` / `rewrite` -> fix the issues, check, packet, review
again (at most config quality.max_rounds rounds, then the user decides). A failed hard gate blocks the reel whatever
its score. After `rf prepare`, look at `project/build/snaps/overview.jpg` and `out/cover.png` yourself before the user
sees anything.
