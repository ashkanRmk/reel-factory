# Resuming a project in the other runtime

1. Stop or finish in runtime A. Any `bin/rf` command there refreshes the runtime lease.
2. In runtime B: "resume the latest project" → `bin/rf resume` (or `bin/rf resume <slug>`). It marks stages whose
   process is gone as `interrupted`, prints the status and the next actions.
3. If A changed the project in the last 20 minutes, B's commands refuse. Wait for the lease to expire or add
   `--takeover` (`bin/rf --takeover next <slug>`); the takeover is recorded.
4. Continue the `rf next` loop. Every artifact, approval and completed stage A produced is reused as it is. Provenance
   says which runtime made it, but validity depends only on fingerprints, so nothing is redone because the runtime
   changed.

What survives a switch: transcripts, source index, content plan and review, approved scenarios, every plan version,
asset manifests, previews, finals, cover / caption / title, quality reports, approvals, open revision requests, retry
counters, stage records. What does not: the previous runtime's conversation. Nothing depends on it.

## Verification status

The state guarantees (atomic writes, lease and takeover, interrupted stages, fingerprint reuse, approvals going
stale) are covered by `tests/test_v3_core.py`. A real switch between Claude Code and Codex has **not** been
verified: on this machine Codex 0.142.5 is logged in, but the account refuses every model
(`model_not_in_accessible_catalog`), so no Codex agent could run (see `codex-setup.md`).
