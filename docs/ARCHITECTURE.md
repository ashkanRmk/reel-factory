# reel-factory architecture (the engine)

This is the deterministic engine (Layer 3). The V3 orchestration layer on top of it (agents, artifacts, state,
runtimes) is described in [architecture-v3.md](architecture-v3.md).

```
source.mp4 (4K, landscape, read only)
  │ rf init / ingest ─────────── cache/audio48k.wav, audio16k.wav, proxy.mp4, analysis/face_src.json
  │ rf transcribe ────────────── transcript/whisper.json (once) → tokens.json (word times), sentences.json, digest.md
  │ Opus reads ALL of digest.md ─ analysis/candidates.json: themes, opportunities, multi-segment scenarios,
  │                                hook options, takeaway, 10-criterion rubric        → rf candidates (score 0-100)
  │ rf select ─────────────────── analysis/selection.json (gated, non-redundant, diversity preferred)  ◆ checkpoint 1
  │ rf reels ──────────────────── reels/<rid>/plan.json skeleton + words.md (narrative order, ~context)
  │ Opus authors ──────────────── plan.json: story, segments+roles, joins, hooks, titles, style, beats, cover, caption
  │ rf check ──────────────────── the editorial contract (rf/reels.py check_plan) + assets
  │ rf packet → fresh reviewer → rf review ─ reels/<rid>/review.json (rounds: rubric, gates, issues)  ◆ review gate
  │ rf prepare (Sonnet runner) ─┬ cut:   plate in NARRATIVE order (one 4K decode → CRF 10), punch-ins at jumps,
  │                             │        voice, word times re-mapped per piece (build/tokens.edit.json)
  │                             ├ build: PersianReel (style pack + components + karaoke captions) + HF lint
  │                             │        + rf/subcheck.py (caption layout / RTL order / no shift / timing)
  │                             ├ snap, cover (rf/covers.py → Playwright), caption.txt, subtitles.srt + .words.json
  │                             └ preview                                                   ◆ checkpoint 2 (video + packaging)
  │ rf repackage ─────────────── cover / title / caption only: no render
  │ rf finish (after approval) ─ Ghost finals.py render + QA → deliverables/<rid>/ → rf qa
  ▼
deliverables/<rid>/ reel.mp4 · cover.png · caption.txt · subtitles.srt · subtitles.words.json · analysis.json
```

## Modules (`rf/`)

| module | role |
|---|---|
| `common.py` | config merge (defaults → `config/local.json` → project), `Project`, stage stamps, file-lock slots, the media env |
| `persian.py` | Persian normalisation, bidi HTML (Latin runs in `<bdi>`), karaoke word spans (`tokens_html(word_ids=)`), SRT RLM, term fixes |
| `ingest.py` / `transcribe.py` | probe, audio, proxy, face track; Whisper once, gap repair, tokens / sentences / digest |
| `select.py` | multi-segment candidates, rubric score 0-100, verdicts, gated greedy selection with a soft diversity reserve |
| `reels.py` | scaffolding, `words.md`, `rf words` / `rf search`, display tokens (single and range fixes, re-aligned), the plan check, video vs package hashes |
| `quality.py` | review packet, review validation / scoring / decision, the review gate, the batch diversity check |
| `reframe.py` / `cut.py` | the virtual camera; narrative-order pieces, join punch-ins, plate, voice, edit maps, lip-sync + colour gates |
| `builder.py` | `PersianReel`: style packs (`brand/styles.json`), 14 components, joins, karaoke captions |
| `subcheck.py` | automated caption check in Chrome: ≤ 2 lines, safe area, RTL / LTR word order, overlay on its word, no shift, timing |
| `covers.py` | 10 cover templates, original icon set, `*accent*` titles, fit and grid-crop checks |
| `assets.py` | external asset search / fetch (Ghost fetchers), per-reel registry + global sha1 cache, licence / attribution check |
| `capabilities.py` | the registry of what can be used (our packs / components + Ghost's full inventory) → docs/CAPABILITIES.md |
| `deliver.py` | cover render, SRT + word timings, caption, packaging, `repackage`, `analysis.json` (every creative decision) |
| `render.py` | Ghost `finals.py` manifest, preview / render under the render lock, video + packaging approvals, the gate |
| `qa.py` / `dashboard.py` / `cli.py` | deliverable QA; the review page (all decisions, per-part revision requests); `bin/rf` |

## Key decisions

- **A reel is a composed story, not a range.** Segments are token ranges in narrative order; reordering is allowed,
  reuse is not (no token twice); every gap and move is justified in `editorial`; `analysis.json` traces each piece to
  its source seconds and its role.
- **Jumps are concealed honestly.** A join between non-contiguous segments gets a framing change (punch), a paper flash,
  or a component that spans it (checked); audio joins get 15 ms fades. Nothing is morphed or invented.
- **Word timing follows the speech.** Karaoke highlights start at each word's own Whisper start, remapped through the
  cut. A fix that merges or re-splits tokens re-aligns the run (first start → last end; split words share it by
  length and are marked `est`, counted by QA). Whole words only per span: Persian shaping is never broken; highlight is
  colour or a clip-path on an overlay copy: no layout change, verified in Chrome by `subcheck.py`.
- **Creative review before rendering.** Rubric (15/15/15/10/10/10/10/5/5/5) as decision support; hard gates no score
  overrides; a fresh reviewer per round, at most 3 rounds; the gate pins the plan's video hash.
- **Style is chosen per reel.** Ten RTL-safe packs adapted from Ghost recipes; one mix-in max per reel for coherence; the
  batch check flags sameness, but nothing forces variety.
- **Video vs packaging.** Approvals and hashes are split: cover, title and caption can change without a re-render.
- **One lossy encode before the final; software decode; locked-off virtual camera; reel fps = source fps** (unchanged).
- **Uncertain words.** When a token's spelling is a guess, re-transcribe only those seconds without a prompt
  (`mlx_whisper.transcribe` on a slice of `cache/audio16k.wav`) and flag the word in `editorial.cuts` for the user's ear.

## Caches

`cache/stamps.json`, `transcript/whisper.json`, `reels/<rid>/project/build/cut.sig`, Ghost's HyperFrames cache,
`assets-cache/` (fetched assets by sha1, shared by every project). Every command can be re-run after a crash.
