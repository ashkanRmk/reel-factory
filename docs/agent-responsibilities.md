# Agent responsibilities

| | content strategist | content critic | creative director | video producer | publishing designer | quality reviewer |
|---|---|---|---|---|---|---|
| scope | whole video; narrative passes batched | all scenarios / one composed plan | one reel | one reel | one reel or a batch | one rendered reel |
| owns | `content-plan`, `reel-plan` | `content-review`, plan review rounds (`review.json`) | `visual-plan`, `asset-requests` | asset registry, `rf prepare` / `rf finish` runs (tools write `asset-manifest`, `render-report`) | `publishing-plan` | `quality-report` |
| gets | full digest + search tools | scenarios WITHOUT self-scores / rationale / risks + source evidence; digest on demand | approved narrative, words, inventory search, brand | composed plan, commands, asset requests | narrative, words, other reels' titles / covers | intent + evidence pack from the actual media |
| never | renders, designs visuals, writes titles | edits plans, approves | changes the spoken narrative | redesigns, silently simplifies (files `rf blocker`) | edits narrative or visuals | approves without looking at the picture |
| brief | `select-content.md`, `reel-narrative.md` | `critique.md` | `visual-direction.md` | `run-reel.md` | `packaging.md` | (agent file) |
| Claude Code (default) | opus, high | opus, high | opus, high | sonnet, medium | sonnet, high | sonnet, high (opus to escalate) |
| Codex (default) | gpt-6.3-astra, xhigh | gpt-6.3-astra, high | gpt-6.3-astra, xhigh | gpt-6.2-sol, medium | gpt-6.2-sol, high | gpt-6.1-terra, high |

The orchestrator (the main session running the skill) interprets requests and runs `rf next`. It delegates, records
the user's decisions, and routes revisions. It does not do the specialists' creative work, and it never approves on
the user's behalf.

Revision routing (`config/pipeline.json` routing): scenario / hook / narrative → strategist; visual / style / scene →
creative director; asset → producer (assets); subtitles / production → producer; title / cover / caption → publishing
designer. Plan-review issue kinds and quality-report `stage` fields are routed the same way by `rf route`.
Loop bounds: content review 3 rounds, plan review 3 rounds (then the user decides), quality review 2 rounds (then
manual review).
