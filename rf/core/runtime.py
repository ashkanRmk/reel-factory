"""Which execution environment is running this command, and the model profile it should use for a role.

The runtime is recorded as provenance only: no artifact and no stage depends on it, so a project moves between
Claude Code and Codex freely. Detection: RF_RUNTIME overrides; Claude Code sets CLAUDECODE=1 in the shells it spawns;
Codex sets CODEX_SANDBOX / CODEX_THREAD_ID style variables (any CODEX_* other than CODEX_HOME counts); else "shell".
"""
from __future__ import annotations

import json
import os

from ..common import ROOT, deep_merge, load_json

RUNTIMES = ("claude-code", "codex")


def detect(env=None):
    env = os.environ if env is None else env
    if env.get("RF_RUNTIME"):
        return env["RF_RUNTIME"]
    if env.get("CLAUDECODE") == "1" or env.get("CLAUDE_CODE_ENTRYPOINT"):
        return "claude-code"
    if any(k.startswith("CODEX_") and k != "CODEX_HOME" for k in env):
        return "codex"
    return "shell"


def models():
    """config/models.json, then config/models.local.json (untracked) on top: the user's model assignments"""
    m = load_json(os.path.join(ROOT, "config", "models.json"))
    loc = os.path.join(ROOT, "config", "models.local.json")
    return deep_merge(m, load_json(loc)) if os.path.exists(loc) else m


def profile(role, runtime=None):
    """{"model": ..., "effort": ...} for a role on a runtime (falls back to the runtime's default)"""
    rt = runtime or detect()
    m = models().get(rt if rt in RUNTIMES else "claude-code", {})
    return {**m.get("default", {}), **m.get(role, {})}


def codex_models():
    """model slug -> supported reasoning efforts, from Codex's own cache (None when Codex is not installed)"""
    p = os.path.expanduser("~/.codex/models_cache.json")
    if not os.path.exists(p):
        return None
    try:
        d = json.load(open(p, encoding="utf-8"))
    except ValueError:
        return None
    out = {}
    for m in d.get("models", d if isinstance(d, list) else []):
        slug = m.get("slug") or m.get("id")
        eff = [e.get("effort") if isinstance(e, dict) else e for e in m.get("supported_reasoning_levels", m.get("reasoning_efforts", []))]
        if slug:
            out[slug] = [e for e in eff if e]
    return out


CLAUDE_MODEL_ALIASES = {"opus", "sonnet", "haiku", "fable", "inherit"}
CLAUDE_EFFORTS = {"low", "medium", "high", "xhigh", "max"}


def check_models():
    """errors in config/models.json against what each runtime accepts (Codex: its own model cache)"""
    errs = []
    m = models()
    for role, p in m.get("claude-code", {}).items():
        mod = p.get("model")
        if mod and mod not in CLAUDE_MODEL_ALIASES and not str(mod).startswith("claude-"):
            errs.append(f"claude-code.{role}.model {mod!r}: use an alias (opus, sonnet, haiku, fable, inherit) or a claude-* id")
        if p.get("effort") and p["effort"] not in CLAUDE_EFFORTS:
            errs.append(f"claude-code.{role}.effort {p['effort']!r} not in {sorted(CLAUDE_EFFORTS)}")
    cm = codex_models()
    for role, p in m.get("codex", {}).items():
        mod, eff = p.get("model"), p.get("effort")
        if cm is None:
            continue
        if mod and mod not in cm:
            errs.append(f"codex.{role}.model {mod!r} is not in ~/.codex/models_cache.json ({', '.join(sorted(cm))})")
        elif mod and eff and cm.get(mod) and eff not in cm[mod]:
            errs.append(f"codex.{role}.effort {eff!r} not supported by {mod} ({cm[mod]})")
    return errs
