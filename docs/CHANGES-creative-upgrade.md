# Creative direction upgrade (2026-12-14)

reel-factory went from "cut a good range and dress it" to "author a reel from the whole video". What changed, why, and
what was validated. Everything here is permanent behaviour (code, config, briefs, SKILL.md), not a one-off.

## Why the old output was weak (diagnosis)

| area | old behaviour | consequence |
|---|---|---|
| selection | a candidate = ONE contiguous sentence range; `cut.py` refused reordered segments | reels opened wherever the range began (r06-c12 opened on «توی شرکت‌ها این مدلی نیستش که…», a line that negates a setup the viewer never heard) |
| hook | one hook, the chronological start | the strongest line on the topic (often minutes later) was never used to open |
| titles | one working title | descriptive labels: «AI حجم کار رو کم نکرده» |
| covers | one template: title on an empty grid, same kicker on all 12 | twelve near-identical text cards |
| style | one fixed "restraint" brand, 6 beat types, "restraint is the brand" in the brief | the same look and rhythm for a confession, a data point and a technical mechanism; none of Ghost's 18 recipes used |
| captions | 4-word cards, static emphasis colour | no word-level sync |
| quality | six self-scores at selection, no critique | nothing challenged a scenario before it was rendered |
| packaging | cover / caption inside the approval hash | changing a title invalidated the video approval |

## What was built

- **Content opportunities and multi-segment scenarios** (`rf/select.py`, `templates/briefs/select-content.md`):
  candidates are segments in narrative order with roles, >= 3 hook options, a takeaway, the 10-criterion rubric (0-100),
  soft diversity (structure, tone). Legacy candidates still load.
- **Narrative composition** (`rf/cut.py`, `rf/reels.py`): any order, no token reused, pieces never share source time;
  joins between distant segments get a punch-in (framing change), a flash, or a covering component (build-checked);
  `analysis.json` traces every piece to source seconds and its role. `rf words` / `rf search` read any part of the video
  without loading the whole transcript.
- **Plan v2 contract** (`check_plan`): story (purpose, audience, takeaway, promise -> delivers, threads resolved),
  hooks, 8+ scored titles (accuracy < 8 refused), style with a reason, every beat with a purpose, caption lint
  (generic CTA, emojis, title repeated), monotony and dead-air warnings, dependent-opener warnings.
- **Independent creative review** (`rf/quality.py`, `templates/briefs/critique.md`): review packet -> a FRESH reviewer
  -> rubric score, 7 hard gates, issues with fixes; strong >= 85 / revise / rewrite / blocked / user-decision after 3
  rounds; `rf cut` refuses until the current plan is `strong` (or the user overrides). `rf batch` checks the collection.
- **Word-level karaoke captions, RTL-correct** (`rf/persian.py`, `rf/builder.py`): one span per whole word (Persian
  shaping intact), English runs grouped in one LTR island, the accent overlay revealed by opacity (color) or width
  from the reading edge (fill: right-to-left for Persian, left-to-right in English); word times are Whisper's, remapped
  through the cut; range fixes re-align merged / split tokens (`est` marks length-shared times). No clip-path or
  filter per word (HyperFrames captures black frames with too many).
- **Automated caption QA** (`rf/subcheck.py`, run by every build; `rf captest`): rendered in Chrome with the brand
  fonts: <= 2 lines, safe area, RTL unit order, LTR inside islands, no split English phrases, overlay exactly on its
  word, zero movement when any word lights, timing monotonic and inside its card.
- **Captions under graphics**: a chest card that leaves room keeps the captions (moved below it); a graphic splits
  caption cards at token level, so no word is ever silently dropped.
- **Ten style packs** (`brand/styles.json`) adapted from Ghost recipes (clean-os, swiss-grid, kinetic-doc, data-story,
  step-deck, hologram-hud, whiteboard, editorial/Face RESULT, product-page, stan-style), one mix-in per reel; **eight new
  components**: counter, compare (with a line-by-line strike), diagram (flow / row / cycle, arrows drawn), chart (needs
  a source), code, ui (labelled illustration), kinetic, quote; plus `where: chest | page | auto`.
- **Capability registry** (`rf capabilities` -> `docs/CAPABILITIES.md`, `docs/capabilities.json`) from the installed
  Ghost Editor: recipes, presets, transitions, caption templates, SFX, which are adapted, what an adaptation needs.
- **Cover engine** (`rf/covers.py`): 10 compositions (poster, metaphor, question, versus, strike, number, diagram,
  terminal, photo, type), 41 original stroke icons (no licence questions), `*accent*` words, fit / grid-crop / thumbnail
  checks. Validated sheet: `docs/validation/cover-templates.jpg` (kept locally, not in git).
- **External assets** (`rf/assets.py`, `rf asset`): Ghost's Wikimedia / Pexels fetchers, a per-reel registry with
  source, licence, author, sha1, a global cache (`assets-cache/`), licence allow-list and caption attribution checks.
- **Packaging split**: video hash vs package hash, `rf approve --package`, `rf repackage` (no render), legacy approvals
  stay valid while unchanged.
- **Dashboard**: every creative decision per reel (titles + alternatives, hook options, purpose, audience, takeaway,
  structure, segments and joins, meaning check, style + reason, beat plan with purposes, assets, review scores, gates,
  reviewer feedback, caption check, QA), per-part revision requests (`rf requests`), packaging-only approval, the batch.
- **Deliverables** add `subtitles.words.json`; `analysis.json` carries story, hooks, titles, style, review, assets.

## Validation on the flow-ai source (same input as the old r06-c12)

- `reels/r06b-c12/plan.json`: the workload-myth topic re-authored as 10 segments (verdict from 13:15 moved to the
  front, scenario from 12:38, metaphor 13:26, evidence 13:52, the answer and his closing verdict 14:14-14:17).
- Three independent review rounds (fresh reviewer each time): **70.0 -> 72.5 -> 75.5**. Round 1 caught a slow hook (the
  belief said twice), a 4x repetition and 23 s of visual monotony; round 2 the remaining repetition and an off-thesis
  list; round 3: all gates pass, minor issues only. Policy: after 3 rounds without `strong`, **the user decides** (the
  gate still refuses `rf cut` until then: by design). The reviewer also caught that `سطحا` had been respelled «چند»;
  an unprompted re-transcription of those seconds supports «صدها» (flagged for the user's ear).
- Technical path validated on a labelled test copy (`projects/flow-ai/validation/zz-test-r06b/`, not a deliverable):
  narrative-order cut (11 pieces, 14 shots, 5 punch-ins), lip sync sample-exact, colour 0.2/255 from the source,
  HyperFrames lint 0 errors, caption check PASS (28 cards, 103 words), preview rendered (64 s). Frames:
  `docs/validation/before-after-r06-c12.jpg`. Mixed Persian-English karaoke: `docs/validation/mixed-captions-karaoke.png`
  (validation images are kept locally, not in git)
  (`rf captest`: 7 real lines, 41 words, PASS).
- Bugs found by this validation and fixed: captions hidden 67 % under chest cards; words dropped when a graphic
  truncated a card; a cycle diagram capped short of the join it had to cover (caught by the cover-join guard); chart bars
  without width; the strike under (not through) a wrapped line; split English islands not detected by the order check
  (now a rule + a rendered regression test); cover overflow in RTL (metaphor), glyph collision (question), long
  `type` words.
- Tests: 45 pass (`.venv/bin/python -m pytest tests`), 2 of them render in Chrome.

## Not done / not validated

- No reel was approved, finished or published; the full batch was not re-authored (one representative reel first, per
  the SKILL). The 12 legacy plans still use the old format: `rf check` will ask them for story, hooks, titles and style
  before they can be re-prepared.
- External asset fetching (`rf asset ... get`) is wired to Ghost's fetchers but was not exercised against the network
  in this run; no reel uses an external asset yet.
- Style packs other than data-story and swiss-grid, and the code / ui / counter / quote / chart-on-page variants, are
  covered by markup and unit tests but not yet seen in a rendered reel.
- Hooks in the top band never fit this source's framing (the head is high in the frame); they fall back to a compact
  chest card that keeps the captions.
- The 35 % "graphics hide the captions" restraint guideline is exceeded (43 %) by the validation plan: an editorial
  call left to the next revision.
