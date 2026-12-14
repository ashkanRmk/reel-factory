# Ghost Editor integration

Ghost Editor (https://github.com/kurbaitaev/ghost-editor) is installed at `~/.claude/skills/ghost-editor` and pinned to
HyperFrames `scripts/HF_VERSION` (0.8.159 at the time of writing). `config/defaults.json` → `ghost_editor` points to it.

## Reused as is

| Ghost Editor | used for |
|---|---|
| `scripts/lib/facereel.py` `Reel` | the composition base of `PersianReel`: GSAP timeline, `zones()` around the face, `guard()` face checks, full-screen / insert budgets, SFX levelled against the voice, `write_page`, metrics |
| `scripts/hf.sh` (HyperFrames pinned) | lint, snapshot, render |
| `scripts/finals.py` | preview (720p check copy), final render (delivery master → Instagram H.264), its QA (`render_report.py`, `broll_qa.py`), the batch manifest and the ledger |
| `scripts/face_track.py` | YuNet face track of the analysis proxy |
| `scripts/transcribe.py` `ANTI_MERGE` | decode settings that stop Whisper from merging words |
| `recipes/seoul-list/snap.py beats` | beat snapshots and the overview sheet |
| `library/sfx` | UI / card / page sounds (brand `sound`) |
| `scripts/doctor.sh` | toolchain check |

## Adapted, not called (the creative toolkit)

`rf capabilities` scans the installed Ghost Editor (18 recipes, 7 presets, transitions, caption templates, SFX) into
`docs/CAPABILITIES.md`. Ghost's recipes build whole HyperFrames pages for vertical sources and have no RTL handling, so
their visual languages are adapted as RTL-safe style packs (`brand/styles.json`, 10 of 18 recipes) rendered by
`PersianReel`; the registry lists what an adaptation of the others would need. Ghost's karaoke-fill caption idea
(base word + accent overlay) is re-implemented for RTL with a width reveal instead of a clip-path. Ghost's fetchers
(`wikimedia_fetch.py`, `broll_fetch.py`) are called by `rf asset`; their manifest rows feed the reel's asset registry.

## Not used, and why

- **Clean OS / Swiss Grid recipes' `assemble.py`**: they assume a vertical source; a 16:9 4K source needs the
  face-aware 9:16 camera in `rf/reframe.py` + `rf/cut.py`. Their visual language is reused as the brand (paper / ink,
  grid, one accent, restrained motion), re-implemented as `PersianReel` components with RTL text.
- **Ghost's `held_plate()`**: it re-encodes the plate to add the tail hold; `cut.py` writes the hold into the CRF-10
  plate in its single encode, and `PersianReel.held_plate()` uses it as is.
- **Grading tools** (`color-grade`, `grade_lib.py`): the picture stays as shot. `grade_lib.py sdr-vf` is used only to
  tone-map an HDR source to SDR, if one ever comes in.

## Upstream changes (kept minimal)

One patch, `upstream/ghost-editor-fps.patch` (applied to the local install):

- `scripts/finals.py` `render()`: the final encode forced `fps=30`, while Ghost's own `render_report.py` checks the
  render against the build's fps. A 25 fps source therefore either failed QA or, built at 30, repeated every 5th
  frame. The patch keeps the delivery master's own frame rate. 30 fps builds are unchanged.

Re-apply after updating Ghost Editor: `git -C ~/.claude/skills/ghost-editor apply ~/.claude/skills/reel-factory/upstream/ghost-editor-fps.patch`
(revert: `git -C ~/.claude/skills/ghost-editor checkout scripts/finals.py`).

## Environment, not code

- PATH: `~/.venvs/media/bin` and `/opt/homebrew/opt/ffmpeg-full/bin` first (Ghost's SKILL.md); `rf` sets it.
- Browser: HyperFrames' bundled `chrome-headless-shell` (156) hangs at launch on this macOS (CDP `Network.enable`
  timeout). `rf` sets HyperFrames' own `HYPERFRAMES_BROWSER_PATH` / `PRODUCER_HEADLESS_SHELL_PATH` to the installed
  Google Chrome (override with `RF_BROWSER`). Running `hf.sh` by hand needs the same two variables.
