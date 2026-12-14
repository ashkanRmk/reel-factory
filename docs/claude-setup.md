# Claude Code setup

Verified on Claude Code 2.1.325.

- Skill: `ln -s "$PWD" ~/.claude/skills/reel-factory` from the repository root. It is discovered as
  `reel-factory`.
- Agents: project subagents `.claude/agents/rf-<role>.md`, generated from `agents/<role>.md` (`bin/rf adapters
  generate`). Frontmatter: `name`, `description`, `tools`, `model`, `effort` (the per-role values come from
  `config/models.json` → `claude-code`). Delegation: the Agent tool with `subagent_type: "rf-<role>"`, one fresh
  instance per task. Each subagent starts in its own context, so it carries none of the orchestrator's history.
- Instructions: `CLAUDE.md` imports `AGENTS.md` (`@AGENTS.md`).
- Permissions the agents need: Bash for `bin/rf` (and `ffmpeg` / `ffprobe` through it), Read / Write / Edit on the
  project folder, WebSearch / WebFetch for the creative director and the producer (assets only). Nothing needs sandbox
  or permission settings weakened. For a headless run:
  `claude -p --permission-mode acceptEdits --allowedTools "Bash(<repo>/bin/rf:*),Bash(bin/rf:*),Read,Write,Edit,Glob,Grep,Agent" "..."`.
- The legacy `~/.claude/agents/reel-runner.md` still works for the old flow. `rf-video-producer` supersedes it.

## What was actually tested (2026-12-14)

A headless `claude -p --model sonnet` orchestrator, with the allowed tools above, ran on a migrated clone of a real
project. It loaded the `reel-factory` skill, ran `bin/rf next`, and delegated the cover revision with the Agent tool
to `subagent_type: "rf-publishing-designer"`. That was a native subagent: 38 messages tagged with the delegation's
`parent_tool_use_id`. The subagent read its context package and briefs, then wrote and submitted
`publishing-plan` v1 itself (provenance: `publishing-designer`, `claude-code`). The orchestrator then ran
`bin/rf compose` and stopped at the approval checkpoint without approving. No video was re-rendered. Not tested
natively: the other five agents (their contracts are covered by `tests/`).
