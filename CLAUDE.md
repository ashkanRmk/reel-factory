# Reel Factory (Claude Code)

@AGENTS.md

Claude Code specifics: the skill is `~/.claude/skills/reel-factory` (a symlink to this repo); the six agents are the
project subagents `rf-<role>` in `.claude/agents/` (delegate with the Agent tool, `subagent_type: "rf-<role>"`, one
fresh instance per task). The legacy `reel-runner` agent (`templates/agents/reel-runner.md`) is superseded by
`rf-video-producer`.
