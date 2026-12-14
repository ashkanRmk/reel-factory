"""config/pipeline.json (+ config/pipeline.local.json, + a project's config.json "pipeline" section)."""
from __future__ import annotations

import os

from ..common import ROOT, deep_merge, load_json


def policy(P=None):
    p = load_json(os.path.join(ROOT, "config", "pipeline.json"))
    loc = os.path.join(ROOT, "config", "pipeline.local.json")
    if os.path.exists(loc):
        p = deep_merge(p, load_json(loc))
    if P is not None:
        p = deep_merge(p, P.cfg.get("pipeline", {}))
    return p
