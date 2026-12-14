# Daily usage (Claude Code or Codex: the same words, the same commands)

Say it in natural language; the orchestrator maps it to these commands (all real, `bin/rf --help`):

| you say | it runs |
|---|---|
| "Create up to 10 reels from ~/Movies/talk.mp4" / "start a new project" | `rf new ~/Movies/talk.mp4 --slug talk` then the `rf next` loop |
| "Show candidate scenarios" / "open the dashboard" | `rf dashboard talk` (http://127.0.0.1:8765) |
| "Approve reels 1, 3, 5 and 7" (scenarios) | edit `analysis/selection.json` to that choice, `rf approve talk selection --note "<your words>"` |
| "Approve reel 3" (preview) / "only its packaging" | `rf approve talk r03-c07 --note "..."` / `--package` |
| "Reject reel 4" | `rf reject talk r04-c10 --note "..."` |
| "Improve the hook of reel 3" | `rf revise talk r03-c07 hook "<your words>"` |
| "Make reel 5 visually more creative" | `rf revise talk r05-c11 visual "..."` |
| "Redesign the cover of reel 7" / "regenerate the caption of reel 2" | `rf revise ... cover "..."` / `caption` (no re-render) |
| "Resume the latest project" | `rf resume` |
| "Process the remaining reels" / "render all approved reels" | the `rf next` loop (one render at a time) |
| "Deliver final assets" | `rf deliver talk` → `deliverables/manifest.json`, `SUMMARY.md` |
| "From now on, never use emojis in captions" (a standing rule) | `rf prefs add --scope caption never use emojis` |

Other commands: `rf status talk`, `rf next talk --json`, `rf mode talk collaborative`, `rf metrics talk`,
`rf models`, `rf adapters check`, `rf capabilities --search <words>`, `rf migrate <old project>`.

A one-off request ("calmer cover for reel 7") is a revision of that reel only. It becomes a standing preference only
when you say so (`--permanent` / `rf prefs`).

Modes: supervised (default; two checkpoints: scenarios, previews), collaborative (adds hook / structure, creative
direction, title / cover), autonomous (`rf mode talk autonomous --note "<your words>"`: no checkpoints, still never
publishes, still stops on blockers and failing quality gates).
