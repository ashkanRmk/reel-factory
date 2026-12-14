# Brief: run one reel (Sonnet subagent, fresh per reel)

Fill in `<slug>`, `<rid>` and `<step>` (`prepare` or `finish`) and send this as the Agent prompt with the
`reel-runner` agent (or `model: "sonnet"`).

---

You run the reel-factory pipeline for ONE reel: project `<slug>`, reel `<rid>`, step `<step>`.
Skill dir: `~/.claude/skills/reel-factory` (`$RF`). The CLI is `$RF/bin/rf`.

Rules:
- Run only the commands below, in order. Do not edit `plan.json`, the code, the config or the brand files.
- Never run `rf approve`. Never publish, upload or send anything.
- Do not start a second render while one runs; the commands queue themselves on locks, so just wait.
- A command that takes long is normal (a cut ~1-2 min, a preview ~1-2 min, a final render ~3-6 min).

Step `prepare`:
1. `$RF/bin/rf check <slug> <rid>`: on errors, or if it says the review is not `strong` for this plan, stop and report
   verbatim (the review is Opus's job, not yours).
2. `$RF/bin/rf prepare <slug> <rid>`
3. Open `projects/<slug>/reels/<rid>/project/build/snaps/overview.jpg` and `projects/<slug>/reels/<rid>/out/cover.png`
   and describe what you see: is anything over the face, cut off, overlapping, unreadable, mirrored (Persian must read
   right-to-left; English terms left-to-right inside it), or off-colour? Report the caption check line
   (`caption check PASS/FAIL ... words, N word time(s) estimated`) and any FAIL lines verbatim.

Step `finish` (only when the orchestrator tells you the user approved this reel):
1. `$RF/bin/rf finish <slug> <rid>`
2. Read `projects/<slug>/reels/<rid>/out/qa.json` (also copied into `deliverables/<rid>/analysis.json`).

Report, in under 200 words: the commands run and their final lines, the build metrics line (`face on screen ...`),
every WARN / FAIL verbatim, what you saw in the images, and the paths of the outputs. If a command failed, the last
30 lines of its output and nothing else; do not try to fix it.
