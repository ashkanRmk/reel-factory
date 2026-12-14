"""External visual assets: find, fetch, register, check. Ghost Editor's fetchers do the searching and downloading
(Wikimedia Commons: archival / historical / technical pictures with author + licence; Pexels / Mixkit: stock clips);
this module puts them in the reel (reels/<rid>/broll/), keeps ONE registry per reel (reels/<rid>/assets.json: source,
licence, author, attribution, sha1, what it is used for) and a global content cache (assets-cache/, by sha1) so an
asset fetched once is reused by every reel and project.

  rf asset search <slug> <rid> wikimedia|pexels <words...>        list hits (no download)
  rf asset get <slug> <rid> wikimedia|pexels <id|url> --beat NAME  download into the reel + register
  rf asset add <slug> <rid> <file> --source URL --license L [--author A] [--credit C] [--what "..."]
                                                                    a file you obtained yourself (a screenshot of a
                                                                    tool's UI from your own account, an official press
                                                                    kit image, your own recording) + register
  rf asset check <slug> <rid>                                       every asset the plan uses is registered, licensed,
                                                                    attributed where the licence asks

Rules: no fabricated screenshots, no unlicensed images, no unrelated stock "for variety". An image that shows a real
product shows the real product (its own screenshot or press kit), never a mock passed off as it (the `ui` component
is a labelled illustration). CC BY / BY-SA need the author credited in the caption (rf asset check says which)."""
from __future__ import annotations

import hashlib
import os
import shutil

from .common import PY, ROOT, Project, ghost, load_json, run, save_json

FETCH = {"wikimedia": "wikimedia_fetch.py", "pexels": "broll_fetch.py", "mixkit": "broll_fetch.py"}


def reg_path(P, rid):
    return P.reel_dir(rid, "assets.json")


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cache_put(path):
    d = os.path.join(ROOT, load_json(os.path.join(ROOT, "config", "defaults.json"))["assets"]["dir"])
    os.makedirs(d, exist_ok=True)
    h = sha1(path)
    dst = os.path.join(d, h + os.path.splitext(path)[1].lower())
    if not os.path.exists(dst):
        shutil.copy(path, dst)
    return h


def registry(P, rid):
    """the reel's registry, merged with the rows Ghost Editor's fetchers wrote to broll/manifest.json"""
    reg = load_json(reg_path(P, rid), {"assets": []})
    have = {a["file"] for a in reg["assets"]}
    man = load_json(P.reel_dir(rid, "broll", "manifest.json"), [])
    for r in man if isinstance(man, list) else []:
        f = r.get("file")
        if f and f not in have and os.path.exists(P.reel_dir(rid, f)):
            reg["assets"].append({"file": f, "source": r.get("page") or r.get("original") or r.get("source"),
                                  "license": r.get("licence") or r.get("license"), "license_url": r.get("licence_url"),
                                  "author": r.get("author"), "credit": r.get("credit"), "kind": r.get("kind", "image"),
                                  "w": r.get("w"), "h": r.get("h"), "people": r.get("people"), "fetched_by": r.get("source"),
                                  "sha1": cache_put(P.reel_dir(rid, f)), "what": r.get("title") or r.get("description", "")})
            have.add(f)
    save_json(reg_path(P, rid), reg)
    return reg


def search(P: Project, rid, src, words):
    G = ghost(P.cfg)
    run([PY, os.path.join(G, "scripts", FETCH[src]), "search", *words])


def get(P: Project, rid, src, ref, beat=""):
    G = ghost(P.cfg)
    d = P.reel_dir(rid, "broll")
    os.makedirs(d, exist_ok=True)
    run([PY, os.path.join(G, "scripts", FETCH[src]), "get", ref, "--dir", d] + (["--beat", beat] if beat else []))
    reg = registry(P, rid)
    print(f"{rid}: {len(reg['assets'])} asset(s) registered in reels/{rid}/assets.json")


def add(P: Project, rid, file, source, license_, author="", credit="", what=""):
    if not os.path.exists(file):
        raise SystemExit(f"{file} not found")
    ok = P.cfg["assets"]["licenses_ok"]
    if not any(license_.lower().startswith(x.lower()) for x in ok):
        raise SystemExit(f"licence {license_!r} is not on the allowed list (config assets.licenses_ok): {', '.join(ok)}")
    d = P.reel_dir(rid, "broll")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, os.path.basename(file))
    if os.path.abspath(file) != os.path.abspath(dst):
        shutil.copy(file, dst)
    reg = registry(P, rid)
    rel = os.path.join("broll", os.path.basename(file))
    reg["assets"] = [a for a in reg["assets"] if a["file"] != rel]
    from PIL import Image
    w = h = None
    try:
        w, h = Image.open(dst).size
    except Exception:  # noqa: BLE001 (a video)
        pass
    reg["assets"].append({"file": rel, "source": source, "license": license_, "author": author, "credit": credit, "what": what,
                          "w": w, "h": h, "sha1": cache_put(dst), "fetched_by": "user"})
    save_json(reg_path(P, rid), reg)
    print(f"{rid}: {rel} registered ({license_}{', ' + author if author else ''})")


def check(P: Project, rid, quiet=False):
    """errors for every asset the plan uses that is missing, unregistered, unlicensed or too small; the credits the
    caption must carry"""
    plan = load_json(P.reel_dir(rid, "plan.json"))
    reg = {a["file"]: a for a in registry(P, rid)["assets"]}
    A = P.cfg["assets"]
    errs, credits = [], []
    uses = [(b.get("src"), b, "broll") for b in plan.get("beats", []) if b.get("type") == "broll"]
    v = plan.get("cover", {}).get("visual") or {}
    if v.get("image"):
        uses.append((v["image"], v, "cover"))
    for f, b, use in uses:
        if not os.path.exists(P.reel_dir(rid, f)):
            errs.append(f"{use} {f}: file not found")
            continue
        r = reg.get(f)
        lic = (b.get("license") or (r or {}).get("license") or "")
        if not r:
            errs.append(f"{use} {f}: not in reels/{rid}/assets.json (rf asset get / add registers it with its source and licence)")
        if not any(lic.lower().startswith(x.lower()) for x in A["licenses_ok"]):
            errs.append(f"{use} {f}: licence {lic!r} is not allowed")
        if r and r.get("people") == "FAIL":
            errs.append(f"{use} {f}: the people check failed (identifiable people)")
        if r and r.get("w") and r["w"] < 720:
            errs.append(f"{use} {f}: {r['w']} px wide is too small for a 1080 px reel")
        if any(lic.lower().startswith(x.lower()) for x in A["licenses_attribution"]):
            who = (r or {}).get("author") or b.get("credit") or "?"
            credits.append(f"{who} ({lic})")
    cap = plan.get("caption", {}).get("text", "")
    for c in credits:
        name = c.split(" (")[0]
        if name and name != "?" and name not in cap:
            errs.append(f"the caption must credit {c} (the licence asks for attribution)")
    if not quiet:
        print(f"{rid}: assets {'OK' if not errs else 'FAIL'} ({len(uses)} used, {len(reg)} registered)")
        for e in errs:
            print("  FAIL " + e)
    return errs, credits
