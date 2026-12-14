# Codex setup

Checked against codex-cli 0.142.5 and its documentation (see the validation notes for what could actually be run).

- Skill: `.agents/skills/reel-factory/SKILL.md` (a symlink to the repo's `SKILL.md`). Codex scans `.agents/skills`
  from the working directory up to the repo root. For use outside the repo, symlink the folder into `~/.agents/skills/`.
- Agents: `.codex/agents/<role>.toml`, generated from `agents/<role>.md`. Fields: `name`, `description`,
  `developer_instructions` (the canonical body), `model`, `model_reasoning_effort` (from `config/models.json` →
  `codex`). Per-agent `sandbox_mode` / `approval_policy` are not supported, so a subagent inherits the parent session's.
  Delegation: ask Codex to spawn the custom agent `<role>` (multi-agent tools: `spawn_agent`, `send_input`, `wait`,
  `close_agent`; `[features] multi_agent = true`, stable in 0.142.5).
- Project config `.codex/config.toml`: `[agents] max_threads = 2`, `max_depth = 1`. Codex reads project `.codex/` only
  for a trusted project. Trust the repository (or a parent folder) in `~/.codex/config.toml`; a parent's trust covers this repo if trust is
  inherited from a parent folder; that inheritance has not been verified here.
- Instructions: `AGENTS.md` at the repo root.
- Sandbox: run Codex with `--sandbox workspace-write` in the repo. The engine writes only inside the repo (`projects/`,
  `.locks/`, `assets-cache/`) and to the system temp folder. Network access is off in Codex's default sandbox, so
  external asset search / fetch (`rf asset`) needs network access granted by you for that session. Do not disable the
  sandbox. Rendering starts Google Chrome (HyperFrames, Playwright), which may not launch inside a sandbox; if it
  fails, run the render step with your approval rather than weakening the sandbox globally.
- Models: `bin/rf models` checks the configured ids against `~/.codex/models_cache.json`. In this session every listed
  model, including Codex's own default `gpt-6.2-sol`, was refused for the logged-in ChatGPT account
  (`model_not_in_accessible_catalog`). Fix the account or plan, then set the working ids in
  `config/models.local.json` and run `bin/rf adapters generate`.
