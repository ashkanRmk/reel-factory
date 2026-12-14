# Changelog

All notable changes to Reel Factory are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [3.0.0] - 2026-12-14

The first public release: a runtime-agnostic, multi-agent studio built on the existing reel engine.

### Added

- **Six specialised agents**: content strategist, content critic, creative director, video producer, publishing
  designer and quality reviewer. Each has one canonical definition in `agents/`. Native Claude Code
  (`.claude/agents/`) and Codex (`.codex/agents/`) definitions are generated from it with `rf adapters generate|check`.
- **One orchestrator skill (`SKILL.md`) shared by Claude Code and Codex**, with `AGENTS.md` and `CLAUDE.md`.
- **Versioned JSON artifact contracts** (`rf/core/schemas/`, 19 schemas). Artifacts are immutable and numbered, and
  each records the role that owns it, its inputs, the runtime and the model.
- **Runtime-independent project state** (`state.json`) with locking, atomic writes, a runtime lease with
  `--takeover`, and recovery of interrupted stages. A project started in one runtime can be resumed in the other.
- **Dependency-aware regeneration**: every stage is fingerprinted against its inputs, so a change redoes only what
  depends on it. A packaging-only change re-renders the cover, never the video.
- **`rf next`**: computes the next actions (tool, delegation, checkpoint, blocked) from the workspace.
- **Supervision modes**: supervised (the default), collaborative and autonomous. Approvals are persisted with the
  user's own words.
- **Revision routing**: requests such as "calmer cover" go to the agent that owns that part. Revision loops are
  bounded.
- **Independent quality review of the rendered video** (`rf evidence`): sampled frames, a contact sheet, loudness,
  silences, a caption check and optional re-transcription.
- **New commands**: `rf new`, `next`, `resume`, `submit`, `compose`, `route`, `revise`, `reject`, `blocker`,
  `evidence`, `manifest`, `mode`, `migrate`, `deliver`, `metrics`, `adapters`, `models`, `prefs` and `validate`.
- **Model profiles per runtime and role** (`config/models.json`) and workflow policy (`config/pipeline.json`), each
  with an untracked local override.
- **`rf migrate`**: adopts projects made before V3 without re-rendering anything.
- **Dashboard**: a pipeline panel, the creative direction, packaging rationale, quality reports and routed requests.
- **Deliverables**: `title.txt` for each reel, plus `deliverables/manifest.json` and `SUMMARY.md` from `rf deliver`.
- **Docs**: the architecture, agent responsibilities, daily usage, Claude Code and Codex setup, and cross-runtime
  resume.
- **An MIT license.**

### Changed

- The creative brief `plan-reel.md` is split into `reel-narrative.md`, `visual-direction.md` and `packaging.md`, one
  per owning agent.
- `rf status` shows the V3 pipeline view. `rf status --engine` gives the previous view.
- Tests that need a Ghost Editor install are skipped, with a reason, when it is missing.

### Notes

- Claude Code delegation is verified end to end. Codex support is generated and validated but not yet verified with a
  live run.
- The earlier creative upgrade (style packs, cover engine, RTL karaoke captions, external assets) is described in
  [docs/CHANGES-creative-upgrade.md](docs/CHANGES-creative-upgrade.md).

[Unreleased]: https://github.com/ashkanRmk/reel-factory/compare/v3.0.0...HEAD
[3.0.0]: https://github.com/ashkanRmk/reel-factory/releases/tag/v3.0.0
