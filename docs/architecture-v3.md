# Reel Factory V3: runtime-agnostic multi-agent architecture

V3 adds an orchestration layer (`rf/core/`) on top of the existing deterministic engine (`rf/*.py` on Ghost Editor).
The engine is unchanged: it still renders from one `reels/<rid>/plan.json`, which is now composed from the artifacts
of three agents. Claude Code and Codex are interchangeable hosts. Nothing in the core depends on either one.

```
Layer 1  Core (rf/core)            stage graph + fingerprints (pipeline.py), artifacts + schemas (artifacts.py,
                                   schemas/), state + locks + lease (state.py), compose/split (compose.py), context
                                   packages (context.py), policy (config/pipeline.json), model profiles (runtime.py)
Layer 2  Runtime adapters           agents/*.md ──rf adapters generate──► .claude/agents/rf-*.md, .codex/agents/*.toml
                                   SKILL.md (Claude: ~/.claude/skills/reel-factory → repo; Codex: .agents/skills/)
                                   CLAUDE.md (@AGENTS.md), AGENTS.md, .codex/config.toml ([agents] limits)
Layer 3  Production engine          rf/{ingest,transcribe,select,reels,cut,reframe,builder,subcheck,covers,deliver,
                                   render,qa,assets,capabilities}.py + Ghost Editor (finals.py, HyperFrames, GSAP,
                                   face tracking, SFX, fetchers) + FFmpeg + MLX Whisper + OpenCV + Playwright
Layer 4  Workspace                  projects/<slug>/: state.json, artifacts/, approvals/, requests/, context/, drafts/,
                                   + the engine's transcript/, analysis/, reels/, deliverables/
```

## The execution graph

```
source.mp4 ─► ingest (tool) ─► transcribe (tool, once) ─► source-metadata / transcript / source-index (artifacts)
  ─► content strategist: content-plan ◄──► content critic: content-review   (bounded: loops.content_review_rounds)
  ─► selection (tool: only critic-approved scenarios, ranked by the CRITIC's scores)
  ─► ◆ scenario-approval (supervised, collaborative) ─► reels (tool: reel-plan v1 per approved scenario)
per reel (independent of every other reel):
  ─► content strategist: reel-plan (narrative; several reels in one context)      ─► ◆ narrative-approval (collab.)
  ─► creative director: visual-plan + asset-requests ─► ◆ visual-approval (collab.) ─► video producer: assets
  ─► publishing designer: publishing-plan (parallel with the visual plan)         ─► ◆ packaging-approval (collab.)
  ─► compose (tool: plan.json + the plan check) ─► content critic: plan review (fresh; the existing >= 85 gate)
  ─► video producer: rf prepare (cut, build, caption check, snapshots, cover, SRT, preview) ─► render-report
  ─► quality reviewer: rf evidence + quality-report (on the actual preview)       (bounded: loops.quality_rounds)
  ─► ◆ preview-approval (supervised, collaborative) ─► rf finish (final render, Ghost QA, delivery, deliverable QA)
  ─► package (packaging-only change after delivery: rf repackage, never a re-render) ─► rf deliver (manifest, summary)
```

`rf next <slug>` computes the executable actions from the workspace alone: `tool` (run it), `delegate` (a native
subagent with a context package, a draft path and a submit command), `checkpoint` (ask the user, record their words),
`blocked`, `wait`, `done`. The host session loops on it. Deterministic logic decides every transition. No model
decides what is done.

## Done, stale, and what re-runs

- An **agent stage** is done when the HEAD version of its artifact was made from the current fingerprints of its inputs
  (recorded in `meta.inputs`). Inputs: content-plan ← source-index; content-review ← content-plan; reel-plan ← that
  reel's scenario (per candidate, so editing one scenario touches one reel); visual-plan / asset-requests ← reel-plan
  (+ publishing-plan when `uses_title`); publishing-plan ← reel-plan; asset-manifest ← asset-requests;
  quality-report ← render-report + publishing-plan.
- A **tool stage** is done when `state.json` records it done for the current fingerprint and its outputs still exist:
  ingest ← source signature + analysis config; transcribe ← ingest + transcription config + term files; production and
  final ← the video hash of `plan.json` (`VIDEO_KEYS`) + asset manifest; package ← the packaging hash (`PACKAGE_KEYS`).
- So: a cover, title or caption change → publishing-plan → compose → packaging approval → `rf repackage`. The video
  fingerprint is unchanged, so no render. A visual change never re-transcribes. A narrative change invalidates that
  reel's visual and publishing plans, review, preview and approval, and nothing in other reels.
- Approvals pin a fingerprint and go stale when the subject changes. The engine's own render gate (`approvals.json`:
  plan hash + built page hash) stays in force underneath.

## State and recovery

- `state.json` (schema `rf/pipeline-state@1`): every write runs under an exclusive `fcntl` lock and is an atomic,
  fsynced replace. The kernel releases the lock when the process dies, so it can never go stale.
- Tool stages: `running` (pid, host, runtime) → `done` (fingerprint, output hashes, seconds) or `failed`. A `running`
  stage whose process is gone is `interrupted`; `rf resume` / `rf next` mark it so. It never counts as done, and an
  interrupted render is re-run.
- Runtime lease: the runtime that last changed a project holds it for `lease_minutes` (20). A mutating command from the
  other runtime is refused until the lease expires, or it can pass `--takeover`, which is recorded in the history. A
  stale lease is simply replaced. User decisions (dashboard, approvals, requests) are never blocked by the lease.
- Artifacts are immutable (`v0001.json` …, written with O_EXCL; `HEAD` names the current version), so every approved
  version is kept. Provenance (role, runtime, model, inputs, time) is recorded, but no artifact depends on it, so a
  stage done in one runtime is valid in the other.

## Separation of concerns

Agents make decisions; tools do everything deterministic: fingerprints, audio, transcription, timestamps and their
remapping, segment mapping (exact source times are computed at submit, never typed), schema validation, caches, renders,
QA, evidence extraction, state. The critic never sees the strategist's self-scores, and the quality reviewer never sees
the pre-production review. Ownership is enforced at submit: only the owning role may store a kind, and everything else
goes through `rf revise`.
