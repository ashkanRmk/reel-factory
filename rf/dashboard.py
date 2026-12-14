"""The local review dashboard: one page per project (candidates with scores and reasons, the proposed selection,
every reel's preview / cover / caption / editorial plan / QA) with approve / request-changes buttons that write
approvals.json. Served on 127.0.0.1 only (stdlib http.server, Range requests for video seeking). Nothing is uploaded."""
from __future__ import annotations

import html
import json
import mimetypes
import os
import re
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import time

from .common import Project, fmt_t, load_json, save_json
from .deliver import finals_name
from .reels import approval_current, plan_hash
from .render import approve, file_hash


ASPECTS = ("scenario", "hook", "visual", "scene", "subtitles", "title", "cover", "caption", "style", "asset")


def state(P: Project):
    from .quality import state as review_state
    from .render import package_state
    cands = load_json(P.path("analysis/candidates.scored.json"), {"candidates": []})
    sel = load_json(P.path("analysis/selection.json"), {})
    appr = load_json(P.path("approvals.json"), {"reels": {}})
    reels = []
    for rid in P.reel_ids():
        plan = load_json(P.reel_dir(rid, "plan.json"))
        name = finals_name(P, rid)
        f = lambda *a: P.reel_dir(rid, *a)  # noqa: E731
        a = appr.get("reels", {}).get(rid, {})
        stale = a.get("status") == "approved" and (not approval_current(a, plan) or
                                                   a.get("index_hash") != file_hash(f("project", "index.html")))
        built = load_json(f("project", "build", "plan.json"), {})
        reels.append({
            "id": rid, "plan": plan, "approval": a, "stale": stale, "package": package_state(P, rid),
            "preview": os.path.exists(f("finals", f"{name} (preview).mp4")) and f"reels/{rid}/finals/{name} (preview).mp4",
            "final": os.path.exists(P.path("deliverables", rid, "reel.mp4")) and f"deliverables/{rid}/reel.mp4",
            "cover": os.path.exists(f("out", "cover.png")) and f"reels/{rid}/out/cover.png",
            "caption": open(f("out", "caption.txt"), encoding="utf-8").read() if os.path.exists(f("out", "caption.txt")) else "",
            "metrics": built.get("metrics"), "joins": built.get("joins", []), "styles_used": built.get("styles_used"),
            "qa": load_json(f("out", "qa.json"), None), "subcheck": load_json(f("project", "build", "subcheck.json"), None),
            "review": load_json(f("review.json"), {}), "review_state": review_state(P, rid),
            "edl": load_json(f("project", "build", "edl_map.json"), {}),
            "assets": load_json(f("assets.json"), {"assets": []}).get("assets", []),
            "requests": [r for r in appr.get("requests", []) if r.get("reel") == rid and not r.get("done")],
            "overview": os.path.exists(f("project", "build", "snaps", "overview.jpg")) and f"reels/{rid}/project/build/snaps/overview.jpg",
            "v3": v3_reel(P, rid),
        })
    return {"slug": P.slug, "meta": P.meta, "candidates": cands.get("candidates", []), "summary": cands.get("video_summary", ""),
            "selection": sel, "approvals": appr, "reels": reels, "batch": load_json(P.path("analysis/batch.json"), None)}


def v3_reel(P, rid):
    """the V3 view of a reel: its stage line, the owners' artifacts and the quality report (never a decorative copy:
    everything here is read from the workspace on every page load)"""
    from .core import artifacts as A
    from .core import pipeline as PL
    try:
        stages = PL.reel_status(P, rid)
    except Exception as e:  # noqa: BLE001
        return {"stages": [("status", "blocked", str(e)[:200])]}
    vp, pp, qr = A.get(P, "visual-plan", rid), A.get(P, "publishing-plan", rid), A.get(P, "quality-report", rid)
    return {"stages": stages, "versions": {k: A.head_version(P, k, rid) for k in ("reel-plan", "visual-plan", "publishing-plan", "quality-report")},
            "direction": vp and vp["data"].get("direction"), "visual_by": vp and f"{vp['meta']['role']} · {vp['meta']['runtime']} · {vp['meta'].get('model')}",
            "publishing": pp and {k: pp["data"].get(k) for k in ("rationale", "consistency_check")},
            "quality": qr and qr["data"], "quality_by": qr and f"{qr['meta']['runtime']} · {qr['meta'].get('model')} · v{qr['meta']['version']}",
            "requests": PL.requests(P, "open", rid)}


def v3_html(v):
    if not v:
        return ""
    chips = "".join(f"<span class='st {'approved' if x == 'done' else 'changes' if x in ('blocked', 'revise', 'stale') else ''}' "
                    f"title='{esc(d)}'>{esc(s)}{'' if x == 'done' else ': ' + esc(x)}</span>" for s, x, d in v["stages"])
    out = f"<div class='k'>Pipeline (V3)</div><div>{chips}</div>"
    dr = v.get("direction")
    if dr:
        out += kv("Creative direction" + (f" ({esc(v['visual_by'])})" if v.get("visual_by") else ""),
                  "".join(f"<div class='sub'><b>{esc(k)}</b>: {esc(dr.get(k))}</div>" for k in ("rationale", "identity", "rhythm", "sound", "transitions", "subtitles") if dr.get(k)), "")
    if v.get("publishing"):
        out += kv("Packaging rationale", esc(v["publishing"].get("rationale")) + (f"<div class='sub'>{esc(v['publishing'].get('consistency_check'))}</div>" if v["publishing"].get("consistency_check") else ""), "")
    q = v.get("quality")
    if q:
        iss = "".join(f"<li><b>[{esc(i['severity'])}] {esc(i['component'])} → {esc(i['stage'])}</b> {esc(i['problem'])} <span class='sub'>fix: {esc(i['fix'])} · {esc(i['evidence'])}</span></li>" for i in q["issues"])
        out += (f"<details open><summary>Quality review on the rendered media · <b>{esc(q['status'])}</b> ({esc(v['quality_by'])})</summary>"
                f"<div>{esc(q['summary'])}</div><div class='sub'>methods: {esc(', '.join(q['inspection']['methods']))}</div>"
                f"<ul>{iss}</ul>" + (f"<div class='warn'>not verified: {esc('; '.join(q['unverified']))}</div>" if q.get("unverified") else "") + "</details>")
    if v.get("requests"):
        out += "<div class='k'>Routed revision requests</div><ul>" + "".join(f"<li>{esc(r['id'])} <b>{esc(r['aspect'])}</b> → {esc(r['route']['role'])}: <span class='fa'>{esc(r['note'])}</span></li>" for r in v["requests"]) + "</ul>"
    return out


def pipeline_panel(P):
    from .core import pipeline as PL
    from .core import state as S
    try:
        st = S.read(P)
        ps = PL.project_status(P, st)
    except Exception as e:  # noqa: BLE001
        return f"<div class='warn'>pipeline state unavailable: {esc(e)}</div>"
    lease = st.get("lease") or {}
    chips = "".join(f"<span class='st {'approved' if x == 'done' else 'changes' if x in ('blocked', 'revise', 'stale') else ''}' title='{esc(d)}'>{esc(s)}{'' if x == 'done' else ': ' + esc(x)}</span>" for s, x, d in ps)
    hist = "".join(f"<li class='sub'>{esc(h.get('at'))} {esc(h.get('event'))} {esc(h.get('stage') or h.get('kind') or h.get('checkpoint') or '')} "
                   f"{esc(h.get('reel') or '')} {esc(h.get('runtime') or h.get('by') or '')}</li>" for h in st.get("history", [])[-12:][::-1])
    return (f"<h2>0 · Pipeline</h2><div class='sub'>mode <b>{esc(PL.mode(P))}</b> · last change from <b>{esc(lease.get('runtime', '-'))}</b> "
            f"at {esc(lease.get('at', '-'))} · state is read from the workspace, so this page works whichever runtime (or none) is running</div>"
            f"<div>{chips}</div><details><summary>recent activity</summary><ul>{hist}</ul></details>")


def esc(s):
    return html.escape(str(s if s is not None else ""))


def kv(label, value, cls="fa"):
    return f"<div class='k'>{esc(label)}</div><div class='{cls}'>{value}</div>" if value not in (None, "", [], {}) else ""


def reel_card(r, P):
    p, a = r["plan"], r["approval"]
    st = "stale (changed after approval)" if r["stale"] else a.get("status", "no preview yet")
    ed, story = p.get("editorial", {}), p.get("story", {})
    tt, hk, sty = p.get("titles", {}), p.get("hooks", {}), p.get("style", {})
    topts = tt.get("options", [])
    chosen_t = topts[tt.get("chosen", 0)]["text"] if topts else p.get("cover", {}).get("title")
    titles = "".join(f"<li class='{'ch' if k == tt.get('chosen') else ''}'><span class='fa'>{esc(o.get('text'))}</span> "
                     f"<span class='sub'>{sum(o.get('scores', {}).values())}</span></li>" for k, o in enumerate(topts))
    hooks = "".join(f"<li class='{'ch' if k == hk.get('chosen') else ''}'><b>{esc(o.get('strategy'))}</b> <span class='fa'>{esc(o.get('line') or o.get('text'))}</span>"
                    f"<div class='sub fa'>{esc(o.get('why'))}</div></li>" for k, o in enumerate(hk.get("options", [])))
    roles = p.get("roles") or []
    pieces = r["edl"].get("pieces", [])
    srcs = "".join(f"<li>{k}. <b>{esc(roles[k] if k < len(roles) else '')}</b> tokens {w0}-{w1}</li>" for k, (w0, w1) in enumerate(p.get("segments", [])))
    if pieces:
        srcs += "<li class='sub'>source: " + " · ".join(f"{fmt_t(x['a'])}-{fmt_t(x['b'])}" for x in pieces) + "</li>"
    joins = " · ".join(f"after {j['after']}: {esc(j['style'])} @ {j['t']}s" for j in r["joins"])
    beats = "".join(f"<li><b>{esc(b.get('type'))}</b> <span class='tag'>{esc(b.get('purpose'))}</span>{' <span class=tag>' + esc(b.get('style')) + '</span>' if b.get('style') else ''} "
                    f"<span class='fa'>{esc(b.get('text') or b.get('term') or b.get('value') or b.get('title') or '')}</span>"
                    f"<div class='sub fa'>{esc(b.get('why', ''))}</div></li>" for b in p.get("beats", []))
    rv = r["review"].get("rounds", [])
    rub = P.cfg["quality"]["rubric"]
    rv_html = ""
    if rv:
        last = rv[-1]
        bars = "".join(f"<tr><td>{esc(P.cfg['quality']['labels'].get(k, k))}</td><td>{last['scores'][k]}</td><td class='sub'>×{w}</td>"
                       f"<td><div class='bar' style='width:{last['scores'][k] * 10}%'></div></td></tr>" for k, w in rub.items())
        gates = "".join(f"<li class='{'' if v else 'bad'}'>{'✓' if v else '✗'} {esc(P.cfg['quality']['gates'].get(k, k))}</li>" for k, v in last.get("gates", {}).items())
        issues = "".join(f"<li><b>[{esc(i.get('severity'))}] {esc(i.get('kind'))}</b> <span class='fa'>{esc(i.get('problem'))}</span><div class='sub fa'>→ {esc(i.get('fix'))}</div></li>"
                         for i in last.get("issues", []))
        rv_html = (f"<details open><summary>Quality review · round {last['round']} · <b>{last['score']}</b> · {esc(last['decision'])}"
                   f" ({len(rv)} round(s))</summary><table class='rb'>{bars}</table><ul class='gates'>{gates}</ul>"
                   f"<div class='k'>Reviewer feedback</div><div class='fa'>{esc(last.get('summary'))}</div><ul>{issues}</ul></details>")
    rs = r["review_state"]
    qa = r["qa"]
    qa_html = (f"<div class='qa {qa['status']}'>Delivery QA {qa['status'].upper()}</div><ul class='sub'>" +
               "".join(f"<li>{esc(c['id'])}: {esc(c['status'])} ({esc(c['value'])})</li>" for c in qa["checks"] if c["status"] != "pass") + "</ul>") if qa else ""
    sc = r["subcheck"]
    sc_html = (f"<div class='qa {sc['status']}'>Subtitle check {sc['status'].upper()}: {sc['cards']} cards, {sc['words']} words, "
               f"{sc['estimated_word_times']} estimated</div>" + "".join(f"<div class='sub'>{esc(e)}</div>" for e in sc["errors"][:6])) if sc else ""
    met = r["metrics"] or {}
    media = (f"<video controls preload='metadata' src='/files/{urllib.parse.quote(r['final'] or r['preview'])}'></video>" if (r["final"] or r["preview"])
             else "<div class='ph'>no preview yet<br><code>rf prepare " + esc(r["id"]) + "</code></div>")
    cover = f"<img src='/files/{urllib.parse.quote(r['cover'])}'>" if r["cover"] else "<div class='ph'>no cover yet</div>"
    ov = f"<details><summary>beat snapshots</summary><img class='ov' src='/files/{urllib.parse.quote(r['overview'])}'></details>" if r["overview"] else ""
    assets = "".join(f"<li>{esc(x['file'])}: {esc(x.get('license'))} · <a href='{esc(x.get('source'))}'>source</a> {esc(x.get('author') or '')}</li>" for x in r["assets"])
    reqs = "".join(f"<li><b>{esc(q['aspect'])}</b> <span class='fa'>{esc(q.get('note'))}</span></li>" for q in r["requests"])
    asp = "".join(f"<option>{x}</option>" for x in ASPECTS)
    return f"""
<section class="reel" id="{esc(r['id'])}">
 <header><h3>{esc(r['id'])} <span class="fa">{esc(chosen_t)}</span></h3>
  <span><span class="st {esc(a.get('status', ''))}">video: {esc(st)}</span> <span class="st {esc(r['package'])}">packaging: {esc(r['package'])}</span>
  <span class="st {'approved' if rs['ok'] else ''}">review: {esc(rs['why'])}</span></span></header>
 <div class="cols">
  <div class="media">{media}</div>
  <div class="cover">{cover}</div>
  <div class="info">
   {kv("Title", f"<div class='big'>{esc(chosen_t)}</div>")}
   {kv("Alternative titles", f"<ol class='alt'>{titles}</ol>" if titles else "")}
   {kv("Instagram caption", f"<pre class='cap'>{esc(r['caption'] or p.get('caption', {}).get('text'))}</pre>")}
   {kv("Narrative purpose", esc(story.get('purpose')))}
   {kv("Target audience", esc(story.get('audience')))}
   {kv("Takeaway (what the viewer gains)", esc(story.get('takeaway')))}
   {kv("Narrative structure", esc(story.get('structure')) + (' · tone ' + esc(story.get('tone')) if story.get('tone') else ''), "")}
   {kv("Hook promise → delivered", esc(story.get('promise')) + ' → ' + esc(story.get('delivers')) if story.get('promise') else '')}
   {kv("Hook options", f"<ol class='alt'>{hooks}</ol>" if hooks else esc(ed.get('hook')))}
   {kv("Source segments (narrative order)", f"<ul>{srcs}</ul>" + (f"<div class='sub'>joins: {joins}</div>" if joins else ""), "")}
   {kv("Meaning check", esc(ed.get('meaning_check')) + (' ' + esc(ed.get('reorder_why')) if ed.get('reorder_why') else ''))}
   {kv("Style", f"<b>{esc(sty.get('id'))}</b>{' + ' + esc(', '.join(sty.get('mix', []))) if sty.get('mix') else ''} <span class='fa'>{esc(sty.get('why'))}</span>", "")}
   {kv("Visual beat plan", f"<ul>{beats or '<li>captions only</li>'}</ul>", "")}
   {kv("External assets", f"<ul>{assets}</ul>" if assets else "")}
   <div class="k">Numbers</div><div class="sub">{esc(met.get('duration'))} s · face on screen {esc(met.get('face_on_screen_pct'))} % · inserts {esc(met.get('inserts'))} · sfx {esc(met.get('sfx'))}</div>
   {rv_html}{sc_html}{qa_html}{ov}
   {v3_html(r.get("v3"))}
   {f"<div class='k'>Open revision requests</div><ul>{reqs}</ul>" if reqs else ""}
   <div class="act" data-kind="reel" data-id="{esc(r['id'])}">
    <textarea placeholder="Notes / requested changes (saved with your decision)">{esc(a.get('note', ''))}</textarea>
    <button class="ok" data-status="approved" {'disabled' if not r['preview'] else ''}>Approve video + packaging</button>
    <button class="ok2" data-status="approved" data-part="package" {'disabled' if not r['cover'] else ''}>Approve packaging only</button>
    <button class="ch" data-status="changes">Request changes</button>
    <button class="no" data-status="rejected">Drop this reel</button>
   </div>
   <div class="act req" data-kind="request" data-id="{esc(r['id'])}">
    <select>{asp}</select><input placeholder="What should change? (regenerates only this part)"><button class="ch" data-status="request">Request revision of this part</button>
   </div>
  </div>
 </div>
</section>"""


def page(P: Project):
    S = state(P)
    m = S["meta"]
    sel_ids = {s["id"] for s in S["selection"].get("selected", [])}
    rej = {r["id"]: r["reason"] for r in S["selection"].get("rejected", [])}
    rub = list(P.cfg["quality"]["rubric"])
    rows = []
    for c in sorted(S["candidates"], key=lambda c: -c.get("score", 0)):
        sc = c.get("scores", {})
        axes = rub if all(k in sc for k in rub) else [k for k in sc]
        badge = '<span class="b ok">selected</span>' if c["id"] in sel_ids else '<span class="b no">not selected</span>'
        segs = " ".join(f"S{x['sentences'][0]}-{x['sentences'][1]}" + (f"<i>{esc(x.get('role'))}</i>" if x.get("role") else "")
                        for x in (c.get("segments") or [{"sentences": c.get("sentences", [0, 0])}]))
        rows.append(f"<tr><td>{esc(c['id'])}</td><td class='fa'>{esc(c.get('title'))}<div class='sub fa'>{esc(c.get('takeaway') or c.get('hook'))}</div></td>"
                    f"<td><b>{c.get('score', '')}</b><div class='sub'>{esc(c.get('verdict', ''))}</div></td>"
                    f"<td class='sub'>{' '.join(f'{k[:4]} {sc.get(k)}' for k in axes)}</td>"
                    f"<td class='sub'>{esc(c.get('structure', ''))}<br>{esc(c.get('tone', ''))}</td><td class='sub'>{segs}</td>"
                    f"<td>{c.get('duration', '')}s</td><td>{badge}<div class='sub'>{esc(rej.get(c['id'], ''))}</div></td>"
                    f"<td class='fa sub'>{esc(c.get('rationale'))}</td></tr>")
    sa = S["approvals"].get("selection", {})
    bt = S["batch"]
    batch = ""
    if bt:
        batch = "<h2>3 · The batch as a collection</h2>" + "".join(f"<div class='sub'><b>{esc(k)}</b>: {esc(v)}</div>" for k, v in bt["shares"].items()) + \
                "".join(f"<div class='warn'>{esc(w)}</div>" for w in bt["warnings"])
    cards = "".join(reel_card(r, P) for r in S["reels"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>reel-factory · {esc(S['slug'])}</title>
<style>
@font-face {{ font-family: Estedad; src: url(/brandfont/estedad-arabic-400-normal.woff2); font-weight: 400; }}
@font-face {{ font-family: Estedad; src: url(/brandfont/estedad-arabic-700-normal.woff2); font-weight: 700; }}
:root {{ --ink: #0A0A0B; --paper: #F3F0EA; --acc: #E2784B; --mute: #8A867F; --line: #dcd7cc; }}
body {{ margin: 0; font: 15px/1.5 -apple-system, Inter, sans-serif; background: var(--paper); color: var(--ink); }}
main {{ max-width: 1560px; margin: 0 auto; padding: 32px 40px 120px; }}
h1 {{ font-size: 28px; margin: 0 0 4px; }} h2 {{ font-size: 20px; margin: 48px 0 12px; border-top: 3px solid var(--ink); padding-top: 12px; }}
.fa {{ font-family: Estedad, sans-serif; direction: rtl; unicode-bidi: plaintext; text-align: right; }}
.sub {{ color: var(--mute); font-size: 13px; }} .warn {{ color: #b8860b; font-size: 13px; }}
table {{ width: 100%; border-collapse: collapse; background: #fff; }} td, th {{ padding: 8px 10px; border-bottom: 1px solid var(--line); vertical-align: top; font-size: 13px; }}
th {{ text-align: left; background: #ebe6dc; position: sticky; top: 0; }} td i {{ color: var(--acc); font-style: normal; margin: 0 4px 0 2px; }}
.b {{ padding: 2px 8px; border-radius: 99px; font-size: 12px; white-space: nowrap; }} .b.ok {{ background: #1f7a4d; color: #fff; }} .b.no {{ background: #e7e2d8; }}
.reel {{ background: #fff; margin: 18px 0; padding: 20px 24px; border-radius: 16px; }}
.reel header {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }} .reel h3 {{ margin: 0; font-size: 18px; }}
.st {{ font-size: 12px; padding: 3px 10px; border-radius: 99px; background: #eee; display: inline-block; margin: 2px; }}
.st.approved {{ background: #1f7a4d; color: #fff; }} .st.changes, .st.stale {{ background: var(--acc); color: #fff; }}
.cols {{ display: grid; grid-template-columns: 300px 300px 1fr; gap: 24px; margin-top: 14px; }}
@media (max-width: 1100px) {{ .cols {{ grid-template-columns: 1fr 1fr; }} .info {{ grid-column: 1 / -1; }} }}
video, .cover img {{ width: 300px; aspect-ratio: 9/16; background: #111; border-radius: 12px; object-fit: cover; }}
.ph {{ width: 300px; aspect-ratio: 9/16; display: grid; place-items: center; background: #eee; border-radius: 12px; color: var(--mute); text-align: center; }}
.k {{ font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--mute); margin-top: 12px; }}
.big {{ font-family: Estedad, sans-serif; direction: rtl; font-size: 24px; font-weight: 700; }} pre.cap {{ white-space: pre-wrap; margin: 0; font: 15px/1.6 Estedad, sans-serif; direction: rtl; }}
ol.alt li.ch {{ font-weight: 700; color: var(--acc); }} .tag {{ font-size: 11px; background: #eee; padding: 1px 6px; border-radius: 6px; }}
table.rb {{ width: 100%; margin-top: 8px; }} table.rb td {{ padding: 3px 6px; border: 0; }} .bar {{ height: 8px; background: var(--acc); border-radius: 4px; }}
ul.gates {{ list-style: none; padding: 0; columns: 2; font-size: 13px; }} ul.gates .bad {{ color: #b00020; font-weight: 700; }}
.act {{ margin-top: 18px; display: flex; flex-wrap: wrap; gap: 8px; }} .act textarea {{ width: 100%; min-height: 60px; font: inherit; }}
.act.req input {{ flex: 1; min-width: 240px; font: inherit; padding: 6px 10px; }}
button {{ font: inherit; padding: 8px 14px; border-radius: 10px; border: 0; cursor: pointer; }} button.ok {{ background: #1f7a4d; color: #fff; }}
button.ok2 {{ background: #2f6fde; color: #fff; }} button.ch {{ background: var(--acc); color: #fff; }} button.no {{ background: #ddd; }} button:disabled {{ opacity: .4; cursor: default; }}
.qa {{ margin-top: 12px; font-weight: 700; }} .qa.pass {{ color: #1f7a4d; }} .qa.warn {{ color: #b8860b; }} .qa.fail {{ color: #b00020; }}
img.ov {{ width: 100%; margin-top: 8px; }} code {{ background: #eee; padding: 1px 5px; border-radius: 4px; }}
#toast {{ position: fixed; bottom: 20px; right: 20px; background: var(--ink); color: #fff; padding: 10px 16px; border-radius: 10px; display: none; }}
</style></head><body><main>
<h1>reel-factory · {esc(S['slug'])}</h1>
<div class="sub">{esc(os.path.basename(m['source']))} · {m['probe']['width']}x{m['probe']['height']} · {m['probe']['fps']:.3f} fps · {m['probe']['duration'] / 60:.1f} min · reels at {m['fps']} fps · nothing is published from here</div>
<p class="fa">{esc(S['summary'])}</p>
{pipeline_panel(P)}
<h2>1 · Content opportunities ({len(S['candidates'])}) and the proposed selection ({len(sel_ids)})</h2>
<div class="act" data-kind="selection" data-id="">
 <span class="st {esc(sa.get('status', ''))}">selection: {esc(sa.get('status', S['selection'].get('status', 'not proposed')))}</span>
 <textarea placeholder="Notes on the selection (e.g. drop c07, add c12)">{esc(sa.get('note', ''))}</textarea>
 <button class="ok" data-status="approved" {'disabled' if not sel_ids else ''}>Approve selection</button><button class="ch" data-status="changes">Request changes</button>
</div>
<table><thead><tr><th>id</th><th>title / takeaway</th><th>score</th><th>rubric</th><th>structure / tone</th><th>segments</th><th>len</th><th>status</th><th>rationale</th></tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan=9>no candidates yet</td></tr>'}</tbody></table>
<h2>2 · Reels ({len(S['reels'])})</h2>
{cards or '<p class="sub">No reels yet.</p>'}
{batch}
</main><div id="toast"></div>
<script>
document.querySelectorAll(".act button").forEach(b => b.addEventListener("click", async () => {{
  const box = b.closest(".act");
  if (location.protocol === "file:") {{ alert("Open the dashboard with `rf dashboard` to record decisions."); return; }}
  const body = box.dataset.kind === "request"
    ? {{ kind: "request", id: box.dataset.id, aspect: box.querySelector("select").value, note: box.querySelector("input").value }}
    : {{ kind: box.dataset.kind, id: box.dataset.id, status: b.dataset.status, part: b.dataset.part || "all", note: box.querySelector("textarea").value }};
  const r = await fetch("/api/decision", {{ method: "POST", headers: {{"Content-Type": "application/json"}}, body: JSON.stringify(body) }});
  const t = document.getElementById("toast"); t.textContent = r.ok ? "Saved" : "Error: " + await r.text();
  t.style.display = "block"; setTimeout(() => location.reload(), 700);
}}));
</script></body></html>"""


def write(P: Project):
    os.makedirs(P.path("dashboard"), exist_ok=True)
    p = P.path("dashboard", "index.html")
    open(p, "w", encoding="utf-8").write(page(P).replace("/files/", "../").replace("/brandfont/", "../../../brand/fonts/"))
    return p


def serve(P: Project, port=8765):
    from .common import ROOT
    root = os.path.realpath(P.dir)
    fonts = os.path.realpath(os.path.join(ROOT, "brand", "fonts"))

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="text/html; charset=utf-8"):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path in ("/", "/index.html"):
                return self._send(200, page(P))
            for pre, base in (("/files/", root), ("/brandfont/", fonts)):
                if u.path.startswith(pre):
                    f = os.path.realpath(os.path.join(base, urllib.parse.unquote(u.path[len(pre):])))
                    if not f.startswith(base + os.sep) or not os.path.isfile(f):
                        return self._send(404, "not found", "text/plain")
                    return self._file(f)
            self._send(404, "not found", "text/plain")

        def _file(self, f):
            size = os.path.getsize(f)
            ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            a, b = 0, size - 1
            m = re.match(r"bytes=(\d*)-(\d*)", rng or "")
            if m:
                a = int(m.group(1)) if m.group(1) else max(0, size - int(m.group(2)))
                b = int(m.group(2)) if m.group(1) and m.group(2) else size - 1
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if m:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            with open(f, "rb") as fh:
                fh.seek(a)
                left = b - a + 1
                while left > 0:
                    chunk = fh.read(min(1 << 20, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)

        def do_POST(self):
            if self.path != "/api/decision":
                return self._send(404, "not found", "text/plain")
            try:
                d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                if d["kind"] == "request":
                    if d.get("id") not in P.reel_ids() or d.get("aspect") not in ASPECTS:
                        raise ValueError("unknown reel or aspect")
                    if not (d.get("note") or "").strip():
                        raise ValueError("say what should change")
                    from .core.pipeline import add_request
                    q = add_request(P, d["id"], d["aspect"], d["note"].strip(), "user", "dashboard")
                    st = load_json(P.path("approvals.json"), {"reels": {}})
                    st.setdefault("requests", []).append({"reel": d["id"], "aspect": d["aspect"], "note": d.get("note", ""),
                                                          "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "done": False, "v3": q["id"]})
                    save_json(P.path("approvals.json"), st)
                    return self._send(200, f"ok: {q['id']} -> {q['route']['role']}", "text/plain")
                if d["status"] not in ("approved", "changes", "rejected"):
                    raise ValueError("bad status")
                from .core.commands import approve_hook
                note = ("dashboard: " + d.get("note", "")).strip()
                if d["kind"] == "selection":
                    approve(P, "selection", None, d["status"], note)
                    approve_hook(P, "selection", d["status"], note)
                elif d["kind"] == "reel" and d.get("id") in P.reel_ids():
                    approve(P, "reel", d["id"], d["status"], note, "package" if d.get("part") == "package" else "all")
                    approve_hook(P, d["id"], d["status"], note, d.get("part") == "package")
                else:
                    raise ValueError("unknown target")
                self._send(200, "ok", "text/plain")
            except Exception as e:  # noqa: BLE001
                self._send(400, str(e), "text/plain")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"dashboard: http://127.0.0.1:{port}/  (Ctrl-C to stop; decisions go to {P.path('approvals.json')})", flush=True)
    srv.serve_forever()
