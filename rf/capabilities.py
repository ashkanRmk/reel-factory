"""The creative capability registry: what can actually be used to tell a reel, read from the INSTALLED Ghost Editor and
from reel-factory itself, refreshed by `rf capabilities` (after a Ghost Editor update, too).

Writes docs/capabilities.json (machine-readable) and docs/CAPABILITIES.md (what the Creative Director reads: compact).

Two layers:
  * usable now (rendered by PersianReel, RTL-safe): the style packs (brand/styles.json), the components (builder.SEC),
    joins, caption modes, cover templates and icons, the SFX library, the asset fetchers.
  * Ghost Editor's full inventory (recipes, presets, transitions, caption templates, catalogs): its recipes build whole
    pages for vertical / LTR sources and have no RTL support, so they are adapted as style packs here, not called.
    A recipe without a pack is listed with what an adaptation would take (a reason to extend, never to ignore it).
"""
from __future__ import annotations

import glob
import json
import os
import re

from .common import ROOT, ghost, load_json, save_json

COMPONENT_DOC = {
    "hook": "the promise line above the head in the first seconds",
    "term": "an English term as engineers write it + its Persian gloss",
    "list": "numbered points landing on the words that say them",
    "number": "a figure the speaker says, big",
    "counter": "a spoken figure counting up to its value",
    "compare": "two sides: myth / reality, before / after, A / B (with a strike-through)",
    "diagram": "nodes and arrows drawn as they are said (flow, row, cycle)",
    "chart": "bars grown as the values are said (a source is required)",
    "code": "an editor window typing real code",
    "ui": "a generic app window with a prompt and answers (labelled illustration)",
    "kinetic": "the speaker's own words, word by word, big (page or top band)",
    "quote": "a full-screen pull quote of the exact words said",
    "statement": "one distilled sentence on a full page (or a question with ؟)",
    "broll": "a licensed still / clip that shows exactly what is said",
}


def first_line(p):
    try:
        for line in open(p, encoding="utf-8"):
            line = line.strip().lstrip("#").strip()
            if line and not line.startswith(("<", "!", "---")):
                return line[:200]
    except OSError:
        pass
    return ""


def recipe_info(d):
    files = sorted(os.path.basename(x) for x in glob.glob(os.path.join(d, "*")))
    readme = next((os.path.join(d, f) for f in files if f.lower().startswith("readme")), None)
    txt = open(readme, encoding="utf-8").read() if readme else ""
    builders = [f for f in files if f.endswith(".py") and f not in ("prep.py", "snap.py", "fetch_fonts.py", "assemble.py")]
    calls = set()
    for b in builders:
        src = open(os.path.join(d, b), encoding="utf-8").read()
        calls |= set(re.findall(r"\n    def ([a-z][a-z0-9_]+)\(self", src))
    cat = os.path.join(d, "catalog.json")
    n_cat = 0
    if os.path.exists(cat):
        try:
            c = json.load(open(cat))
            n_cat = len(c) if isinstance(c, list) else len(c.get("elements", c))
        except Exception:  # noqa: BLE001
            pass
    needs = [k for k, pat in (("matte", r"matte"), ("gemini", r"GEMINI"), ("elevenlabs", r"ElevenLabs|ELEVENLABS"),
                              ("apify", r"APIFY")) if re.search(pat, txt)]
    status = "experimental" if re.search(r"not been rendered|still has to be proven|smoke[- ]tested|experimental", txt, re.I) else "stable"
    return {"id": os.path.basename(d), "about": first_line(readme) if readme else "", "builders": builders,
            "calls": sorted(c for c in calls if not c.startswith("_"))[:60], "catalog_elements": n_cat, "needs": needs,
            "status": status, "rtl": False}


def build():
    G = ghost()
    from .builder import SEC, styles
    from .covers import ICONS, TEMPLATES
    packs = styles()
    adapted = {}
    for k, v in packs.items():
        m = re.search(r"recipes/([a-z-]+)", v.get("from", ""))
        adapted[m.group(1) if m else v.get("from", k)] = k
    recipes = [recipe_info(d) for d in sorted(glob.glob(os.path.join(G, "recipes", "*"))) if os.path.isdir(d)]
    for r in recipes:
        r["pack"] = adapted.get(r["id"])
        if not r["pack"]:
            r["adapt"] = ("not adapted yet: its look would become a pack in brand/styles.json (+ components in rf/builder.py "
                          "if it needs a new kind of scene); " + ("needs " + ", ".join(r["needs"]) if r["needs"] else "no external services"))
    presets = {}
    for f in sorted(glob.glob(os.path.join(G, "styles", "*.json"))):
        s = load_json(f)
        presets[os.path.basename(f)[:-5]] = {"about": s.get("_about", "")[:160], "accent": (s.get("brand") or {}).get("accent"),
                                            "captions": s.get("captions") if isinstance(s.get("captions"), str) else (s.get("captions") or {}).get("style")}
    sfx = load_json(os.path.join(G, "library", "sfx", "manifest.json"), {})
    roles = {}
    for k, v in sfx.items():
        roles.setdefault(v.get("role", "?"), []).append(k)
    tr = os.path.join(G, "scripts", "transitions.py")
    trans = sorted(set(re.findall(r'^\s*"([a-z_]+)":\s*\{', open(tr, encoding="utf-8").read(), re.M)))[:40] if os.path.exists(tr) else []
    capt = os.path.join(G, "scripts", "lib", "caption-templates.mjs")
    ctpl = re.findall(r'^\s*"([a-z-]+)":\s*\{\s*$', open(capt, encoding="utf-8").read(), re.M) if os.path.exists(capt) else []
    music = load_json(os.path.join(G, "library", "music", "manifest.json"), {})
    reg = {
        "ghost_editor": G.replace(os.path.expanduser("~"), "~", 1), "generated_by": "rf capabilities",
        "usable": {
            "style_packs": {k: {"label": v.get("label"), "from": v.get("from"), "suits": v.get("suits"), "tone": v.get("tone"),
                                "caption_mode": v["caption"]["mode"], "page_cap_s": v.get("page_cap")} for k, v in packs.items()},
            "components": {k: COMPONENT_DOC.get(k, "") for k in sorted(SEC)},
            "joins": {"punch": "framing changes across the join (default)", "flash": "a short paper flash", "cut": "plain cut",
                      "cover": "a component spans the join"},
            "caption_modes": {"color": "the word lights in the accent", "fill": "the accent sweeps through the word in reading direction"},
            "cover_templates": list(TEMPLATES), "cover_icons": sorted(ICONS),
            "sfx": {k: sorted(v) for k, v in roles.items()},
            "music": sorted(music)[:40] if isinstance(music, dict) else [],
            "asset_sources": {"wikimedia": "Commons, author + licence recorded, no key", "pexels": "stock clips, Pexels licence, no key",
                              "add": "your own screenshot / press kit / recording with source + licence"},
        },
        "ghost_inventory": {"recipes": recipes, "presets": presets, "transitions": trans, "caption_templates": ctpl},
    }
    save_json(os.path.join(ROOT, "docs", "capabilities.json"), reg)
    L = ["# Creative capabilities (generated by `rf capabilities`; do not edit by hand)", "",
         f"Ghost Editor: `{G.replace(os.path.expanduser('~'), '~', 1)}`. Everything under **Usable now** renders in a Persian reel today. The Ghost inventory below it is "
         "the full toolkit to draw on and extend: its recipes have no RTL support and build whole pages, so their looks are "
         "adapted here as style packs.", "", "## Usable now", "", "### Style packs (plan.style.id; one mix-in allowed per reel)", "",
         "| pack | from | suits | captions | page cap |", "|---|---|---|---|---|"]
    for k, v in reg["usable"]["style_packs"].items():
        L.append(f"| `{k}` | {v['from']} | {v['suits']} | {v['caption_mode']} | {v['page_cap_s']} s |")
    L += ["", "### Components (plan.beats[].type)", ""] + [f"- `{k}`: {v}" for k, v in reg["usable"]["components"].items()]
    L += ["", "### Joins between distant segments", ""] + [f"- `{k}`: {v}" for k, v in reg["usable"]["joins"].items()]
    L += ["", "### Covers", "", "templates: " + ", ".join(f"`{t}`" for t in TEMPLATES), "", "icons: " + ", ".join(sorted(ICONS))]
    L += ["", "### Sound (Ghost library, levelled against the voice)", ""] + [f"- {k}: {', '.join(v[:14])}{' ...' if len(v) > 14 else ''}" for k, v in reg["usable"]["sfx"].items()]
    L += ["", "### External assets", ""] + [f"- `{k}`: {v}" for k, v in reg["usable"]["asset_sources"].items()]
    L += ["", "## Ghost Editor inventory", "", "| recipe | adapted as | status | needs | catalog | about |", "|---|---|---|---|---|---|"]
    for r in recipes:
        L.append(f"| `{r['id']}` | {('`' + r['pack'] + '`') if r['pack'] else 'not yet'} | {r['status']} | {', '.join(r['needs']) or '-'} | "
                 f"{r['catalog_elements'] or '-'} | {r['about'][:110]} |")
    L += ["", "Presets: " + ", ".join(f"`{k}`" for k in presets), "", "Caption templates: " + ", ".join(ctpl),
          "", "Transitions (Ghost, for full-frame joins): " + ", ".join(trans[:30])]
    open(os.path.join(ROOT, "docs", "CAPABILITIES.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"capabilities: {len(packs)} packs, {len(SEC)} components, {len(TEMPLATES)} cover templates, {len(ICONS)} icons, "
          f"{len(recipes)} Ghost recipes ({sum(1 for r in recipes if r['pack'])} adapted) -> docs/CAPABILITIES.md, docs/capabilities.json")
    return reg


def search(query):
    """search the registry (docs/capabilities.json, regenerated from the installed Ghost Editor by `rf capabilities`):
    every pack, component, join, caption mode, cover template / icon, SFX, recipe, preset and caption template whose
    name or description contains all the words; agents load details on demand instead of the whole registry"""
    reg = os.path.join(ROOT, "docs", "capabilities.json")
    if not os.path.exists(reg):
        build()
    d = json.load(open(reg, encoding="utf-8"))
    words = [w.lower() for w in query.split()]
    hits = []

    def walk(section, v):
        if isinstance(v, dict):
            items = v.items()
        elif isinstance(v, list):
            items = [((x.get("id") if isinstance(x, dict) else x), x) for x in v]
        else:
            return
        for name, body in items:
            text = f"{section} {name} {json.dumps(body, ensure_ascii=False)}".lower()
            if all(w in text for w in words):
                hits.append((section, name, body))
    for sec, v in d.get("usable", {}).items():
        walk(sec, v)
    for sec, v in d.get("ghost_inventory", {}).items():
        walk("ghost:" + sec, v)
    for sec, name, body in hits[:40]:
        b = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
        print(f"  {sec:<22} {name}: {b[:300]}")
    print(f"{len(hits)} match(es) for «{query}» in docs/capabilities.json ({d.get('ghost_editor')}); details: docs/CAPABILITIES.md")
    return hits
