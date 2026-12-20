"""NaqshaCheck AI: Streamlit edition.

Runs the same engine and agents as the FastAPI + React app (backend/app), in-process.
Deploy on Streamlit Community Cloud with main file `streamlit_app.py`.
Secrets (optional): ANTHROPIC_API_KEY, OPENAI_API_KEY (also enables voice transcription).
"""
from __future__ import annotations

import html
import json
import os
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))

st.set_page_config(page_title="NaqshaCheck AI · plan pre-scrutiny", page_icon="🏠", layout="wide", initial_sidebar_state="expanded")

# Streamlit secrets -> environment, before the backend reads them
try:
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_MODEL", "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL", "LLM_PROVIDER"):
        if k in st.secrets and str(st.secrets[k]).strip():
            os.environ[k] = str(st.secrets[k]).strip()
except Exception:  # noqa: BLE001  (no secrets file locally)
    pass

from app import store  # noqa: E402
from app.agents import helpdesk, language, llm, orchestrator, rule_extractor  # noqa: E402
from app.geometry.location import JURISDICTIONS  # noqa: E402
from app.main import DEMO_SITES, METRIC_RULE, SAMPLES, UPLOADS, _new_submission, _sample_path, seed  # noqa: E402
from app.report import build_pdf, plan_to_dxf  # noqa: E402


@st.cache_resource
def _boot():
    seed()
    return True


_boot()

GREEN, RED, SAFFRON, SKY = "#2FD08A", "#F2545B", "#F5A524", "#8EC5FF"
VERDICT = {
    "COMPLIANT": ("Compliant", GREEN),
    "NON_COMPLIANT": ("Non-compliant", RED),
    "NEEDS_OFFICER_REVIEW": ("Needs officer review", SAFFRON),
}
STATUS = {"processing": "Agents working", "awaiting_officer": "Awaiting officer", "approved": "Approved by officer",
          "returned": "Returned with objections", "error": "Could not read drawing"}
SCHEMES = {"Johar Town": ("LDA", 31.4697, 74.2728), "DHA Phase 6": ("LDA", 31.472, 74.457), "Bahria Town Lahore": ("LDA", 31.37, 74.185),
           "Gulberg III": ("LDA", 31.512, 74.345), "Model Town": ("LDA", 31.483, 74.326), "Wapda Town": ("LDA", 31.43, 74.265),
           "F-11, Islamabad": ("CDA", 33.683, 72.988), "Madina Town, Faisalabad": ("FDA", 31.43, 73.11),
           "Satellite Town, Rawalpindi": ("RDA", 33.638, 73.07), "Gulgasht, Multan": ("MDA", 30.22, 71.48)}

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Unbounded:wght@600;700&family=Noto+Nastaliq+Urdu&display=swap');
h1, .nc-display { font-family: 'Unbounded', sans-serif !important; letter-spacing: -0.02em; }
.nc-badge { display:inline-block; padding:2px 10px; border-radius:4px; font-weight:600; font-size:0.85rem; border:1px solid; }
.nc-card { border:1px solid #1D4A33; background:#0B2418; border-radius:8px; padding:14px 16px; margin-bottom:10px; }
.nc-urdu { font-family: 'Noto Nastaliq Urdu', serif; direction: rtl; line-height: 2.3; }
.nc-muted { color:#A6C9B6; font-size:0.85rem; }
[data-testid="stSidebar"] { border-right: 1px solid #1D4A33; }
</style>""", unsafe_allow_html=True)


def badge(v: str | None) -> str:
    if not v:
        return '<span class="nc-badge" style="color:#A6C9B6;border-color:#1D4A33">Checking</span>'
    label, c = VERDICT[v]
    return f'<span class="nc-badge" style="color:{c};border-color:{c}55;background:{c}1A">{label}</span>'


# ---------------------------------------------------------------- core actions (same as the API)
def submit(raw: bytes, name: str, applicant: str, authority: str, scheme: str, plot_no: str, marla: float | None, site: dict | None) -> str:
    import hashlib

    ext = Path(name).suffix.lower()
    source = {".dxf": "dxf", ".json": "json"}.get(ext, "raster")
    sha = hashlib.sha256(raw).hexdigest()
    sub = _new_submission(applicant=applicant, authority=authority, scheme=scheme, plot_no=plot_no, declared_marla=marla,
                          file_name=name, file_sha256=sha, source_type=source)
    if site:
        sub["data"]["site"] = site
    (UPLOADS / f"{sub['id']}{ext}").write_bytes(raw)
    store.save_submission(sub)
    store.audit("APPLICATION_SUBMITTED", applicant or "Applicant", "applicant", sub["id"], {"file": name, "sha256": sha, "authority": authority, "channel": "streamlit"})
    orchestrator.run(sub["id"], raw, json.loads(raw) if source == "json" else None)
    return sub["id"]


def apply_fix(sid: str, option: str) -> str:
    import hashlib

    s = store.get_submission(sid)
    d = s["data"]
    if option == "geometric":
        plan, label = d["fixed_plan"], "geometric fix"
    else:
        o = d["design_fixes"][int(option.split("-")[1])]
        plan, label = o["plan"], f"design option: {o['title']}"
    raw = json.dumps(plan).encode()
    sub = _new_submission(applicant=s["applicant"], authority=s["authority"], scheme=s["scheme"], plot_no=s["plot_no"], declared_marla=s["declared_marla"],
                          file_name=f"{Path(s['file_name']).stem}-rev{s['revision'] + 1}.json", file_sha256=hashlib.sha256(raw).hexdigest(), source_type="json")
    sub["parent_id"], sub["revision"] = sid, s["revision"] + 1
    if d.get("site"):
        sub["data"]["site"] = d["site"]
    store.save_submission(sub)
    store.audit("FIX_APPLIED", s["applicant"] or "Applicant", "applicant", sub["id"], {"from": sid, "fix": label})
    orchestrator.run(sub["id"], None, plan)
    return sub["id"]


def open_app(sid: str):
    st.session_state["app_id"] = sid
    st.switch_page(PAGES["application"])


# ---------------------------------------------------------------- drawing (SVG on drafting paper)
def plan_svg(plan: dict, findings: list[dict], numbers: dict, fixed: dict | None = None, m: dict | None = None, decision: dict | None = None) -> str:
    xs = [p[0] for p in plan["plot"]]
    ys = [p[1] for p in plan["plot"]]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    span = max(maxx - minx, maxy - miny)
    pad = span * 0.14
    fs = span / 34
    vb = f"{minx - pad} {-(maxy + pad)} {maxx - minx + 2 * pad} {maxy - miny + 2 * pad}"
    P = lambda pts: " ".join(f"{x},{-y}" for x, y in pts)  # noqa: E731

    def cen(poly):
        return sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)

    out = [f'<svg viewBox="{vb}" xmlns="http://www.w3.org/2000/svg" style="width:100%;height:560px;background:#F5F6F1;'
           f'background-image:linear-gradient(#E4E9EC 1px,transparent 1px),linear-gradient(90deg,#E4E9EC 1px,transparent 1px);background-size:24px 24px;border:1.5px solid #1B2A3A;border-radius:4px">',
           f'<defs><pattern id="hr" width="{fs*.6}" height="{fs*.6}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="{fs*.6}" stroke="#C8312B" stroke-width="{fs*.12}"/></pattern>'
           f'<pattern id="ho" width="{fs*.6}" height="{fs*.6}" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)"><line x1="0" y1="0" x2="0" y2="{fs*.6}" stroke="#A8681A" stroke-width="{fs*.12}"/></pattern></defs>']
    if plan.get("road"):
        out.append(f'<polyline points="{P(plan["road"])}" fill="none" stroke="#7D8B99" stroke-width="{fs*.08}" stroke-dasharray="{fs*.6} {fs*.25}"/>')
        rx, ry = cen(plan["road"])
        out.append(f'<text x="{rx}" y="{-ry + fs*1.4}" font-size="{fs*.9}" fill="#7D8B99" text-anchor="middle" font-family="sans-serif">Road</text>')
    out.append(f'<polygon points="{P(plan["plot"])}" fill="#fff" fill-opacity=".6" stroke="#1B2A3A" stroke-width="{fs*.1}" stroke-dasharray="{fs*.9} {fs*.25} {fs*.2} {fs*.25}"/>')
    gf = next((f for f in plan["floors"] if f["level"] == 0), None)
    if gf:
        out.append(f'<polygon points="{P(gf["polygon"])}" fill="#DCE6F2" fill-opacity=".8" stroke="#1F4E8C" stroke-width="{fs*.14}"/>')
    for r in plan["rooms"]:
        if r["level"] != 0:
            continue
        cx, cy = cen(r["polygon"])
        out.append(f'<polygon points="{P(r["polygon"])}" fill="none" stroke="#5E86B8" stroke-width="{fs*.05}"/>')
        out.append(f'<text x="{cx}" y="{-cy}" font-size="{fs*.62}" fill="#1B2A3A" text-anchor="middle" font-family="sans-serif" font-weight="600">{html.escape(r["name"])}</text>')
    for w in plan["windows"]:
        out.append(f'<polyline points="{P(w)}" fill="none" stroke="#1F4E8C" stroke-width="{fs*.28}"/>')
    if fixed:
        ff = next((f for f in fixed["floors"] if f["level"] == 0), None)
        if ff:
            out.append(f'<polygon points="{P(ff["polygon"])}" fill="#1E7A4A" fill-opacity=".08" stroke="#1E7A4A" stroke-width="{fs*.15}" stroke-dasharray="{fs*.45} {fs*.25}"/>')
    whole = {"LDA-COV-01", "LDA-FAR-01", "LDA-HT-01", "LDA-STOREY-01", "LDA-SIZE-01"}
    for f in findings:
        if f["status"] == "PASS" or not f.get("highlight") or (f.get("level") or 0) != 0:
            continue
        fail = f["status"] == "FAIL"
        col = "#C8312B" if fail else "#A8681A"
        for poly in f["highlight"]:
            if f.get("base_rule") in whole:
                out.append(f'<polygon points="{P(poly)}" fill="none" stroke="{col}" stroke-width="{fs*.18}" stroke-dasharray="{fs*.12} {fs*.3}"/>')
            else:
                out.append(f'<polygon points="{P(poly)}" fill="url(#{"hr" if fail else "ho"})" stroke="{col}" stroke-width="{fs*.09}"/>')
        poly = max(f["highlight"], key=len)
        cx, cy = (max(poly, key=lambda p: p[0] + p[1]) if f.get("base_rule") in whole else cen(poly))
        out.append(f'<circle cx="{cx}" cy="{-cy}" r="{fs*1.0}" fill="{col}" stroke="#fff" stroke-width="{fs*.08}"/>'
                   f'<text x="{cx}" y="{-cy + fs*.35}" font-size="{fs*1.0}" fill="#fff" text-anchor="middle" font-family="sans-serif" font-weight="700">{numbers.get(f["rule_id"], "")}</text>')
    if decision:
        ok = decision["decision"] == "approve"
        c = "#1E7A4A" if ok else "#C8312B"
        sx, sy = minx + span * 0.12, -(maxy - span * 0.1)
        out.append(f'<g transform="rotate(-8 {sx} {sy})"><circle cx="{sx}" cy="{sy}" r="{fs*4}" fill="#F5F6F1" fill-opacity=".85" stroke="{c}" stroke-width="{fs*.25}"/>'
                   f'<text x="{sx}" y="{sy + fs*.4}" font-size="{fs*1.15}" fill="{c}" text-anchor="middle" font-family="sans-serif" font-weight="900">{"APPROVED" if ok else "RETURNED"}</text>'
                   f'<text x="{sx}" y="{sy + fs*1.6}" font-size="{fs*.55}" fill="{c}" text-anchor="middle" font-family="sans-serif">{html.escape(decision["officer"])}</text></g>')
    out.append("</svg>")
    return "".join(out)


def satellite_map(plan: dict, site: dict, findings: list[dict], fixed: dict | None):
    import math

    import folium
    from streamlit_folium import st_folium

    xs = [p[0] for p in plan["plot"]]
    ys = [p[1] for p in plan["plot"]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    th = -math.radians(site.get("rotation", 0) or 0)
    mlat, mlng = 111320, 111320 * math.cos(math.radians(site["lat"]))

    def ll(poly):
        out = []
        for x, y in poly:
            e0, n0 = (x - cx) * 0.3048, (y - cy) * 0.3048
            e, n = e0 * math.cos(th) - n0 * math.sin(th), e0 * math.sin(th) + n0 * math.cos(th)
            out.append([site["lat"] + n / mlat, site["lng"] + e / mlng])
        return out

    fm = folium.Map(location=[site["lat"], site["lng"]], zoom_start=19, max_zoom=21, tiles=None, control_scale=True)
    folium.TileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                     attr="Imagery © Esri, Maxar, Earthstar Geographics", name="Satellite", max_native_zoom=19, max_zoom=21).add_to(fm)
    folium.Polygon(ll(plan["plot"]), color="#FFFFFF", weight=2, dash_array="10 4 2 4", fill=False, tooltip="Plot boundary").add_to(fm)
    gf = next((f for f in plan["floors"] if f["level"] == 0), None)
    if gf:
        folium.Polygon(ll(gf["polygon"]), color=GREEN, weight=2, fill=True, fill_opacity=0.25, tooltip="Ground-floor footprint").add_to(fm)
    for r in plan["rooms"]:
        if r["level"] == 0:
            folium.Polygon(ll(r["polygon"]), color="#B5D8FF", weight=1, fill=False, tooltip=r["name"]).add_to(fm)
    for f in findings:
        if f["status"] != "PASS" and (f.get("level") or 0) == 0:
            for poly in f.get("highlight") or []:
                folium.Polygon(ll(poly), color=RED if f["status"] == "FAIL" else SAFFRON, weight=2, fill=True, fill_opacity=0.3, tooltip=f["title"]).add_to(fm)
    if fixed:
        ff = next((f for f in fixed["floors"] if f["level"] == 0), None)
        if ff:
            folium.Polygon(ll(ff["polygon"]), color="#5EE0A5", weight=2.5, dash_array="6 5", fill=False, tooltip="Footprint after suggested fix").add_to(fm)
    fm.fit_bounds(ll(plan["plot"]), padding=(60, 60))
    st_folium(fm, height=520, use_container_width=True, returned_objects=[], key=f"sat-{site['lat']}-{site.get('rotation')}")


def speak_button(text: str, key: str):
    """Read-aloud with the browser's speech engine (click needed by browser rules)."""
    import streamlit.components.v1 as components

    t = json.dumps(text)
    components.html(f"""
    <button id="b" style="background:#0B2418;color:#2FD08A;border:1px solid #1D4A33;border-radius:6px;padding:4px 10px;font:600 12px sans-serif;cursor:pointer">🔊 Listen</button>
    <script>
    const t = {t}; const ur = /[\\u0600-\\u06FF]/.test(t);
    document.getElementById('b').onclick = () => {{
      speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(t);
      const v = speechSynthesis.getVoices().find(x => x.lang.toLowerCase().startsWith(ur ? 'ur' : 'en'));
      u.lang = v ? v.lang : (ur ? 'ur-PK' : 'en-US'); if (v) u.voice = v; speechSynthesis.speak(u); }};
    </script>""", height=36)


# ---------------------------------------------------------------- sidebar
def sidebar():
    with st.sidebar:
        st.markdown('<div class="nc-display" style="font-size:22px;font-weight:700">Naqsha<span style="color:#2FD08A">Check</span></div>'
                    '<div class="nc-muted">Plan pre-scrutiny for Pakistan</div>', unsafe_allow_html=True)
        st.divider()
        st.session_state.setdefault("role", "Applicant or architect")
        st.selectbox("Viewing as", ["Applicant or architect", "Authority officer", "Town planner (rules)"], key="role")
        st.text_input("Your name", key="user_name", placeholder="Muhammad Safdar")
        info = orchestrator.system_info()
        st.caption(f"Verdict engine: deterministic v{info['engine_version']}  \n"
                   f"Language model: {'offline templates' if info['llm_provider'] == 'none' else info['llm_model']}  \n"
                   f"Supervisor: {'agentic (tool use)' if info['supervisor_mode'] == 'agentic' else 'fixed workflow'}")
        st.caption("Streamlit edition. The full React app (globe, voice input) is in the same GitHub repo.")


# ---------------------------------------------------------------- pages
def page_dashboard():
    import pydeck as pdk

    subs = store.list_submissions()
    c1, c2 = st.columns([1.15, 1])
    with c1:
        st.markdown('<p style="color:#2FD08A;font-weight:600;margin-bottom:0">Building-plan pre-scrutiny for Pakistan</p>', unsafe_allow_html=True)
        st.title("Check a house plan against the bye‑laws in seconds.")
        st.write("Seven AI agents read the drawing, measure it, verify the site on satellite imagery and explain every finding "
                 "in English and Urdu. A deterministic engine gives the result. An authority officer signs off.")
        b1, b2 = st.columns(2)
        if b1.button("Check a plan", type="primary", use_container_width=True):
            st.switch_page(PAGES["new"])
        if b2.button("Add demo applications" if subs else "Load demo activity", use_container_width=True):
            with st.spinner("Creating 12 demo applications across Pakistan…"):
                from app.main import demo_seed
                demo_seed()
            st.rerun()
        k = st.columns(4)
        k[0].metric("Applications", len(subs))
        k[1].metric("Compliant", sum(1 for s in subs if s["verdict"] == "COMPLIANT"))
        k[2].metric("Non-compliant", sum(1 for s in subs if s["verdict"] == "NON_COMPLIANT"))
        k[3].metric("Officer review", sum(1 for s in subs if s["verdict"] == "NEEDS_OFFICER_REVIEW"))
        chain = store.audit_verify()
        st.caption(f"Audit chain: {'intact' if chain['valid'] else 'BROKEN'} · {chain['checked']} entries")
    with c2:
        pts = []
        for row in subs[:200]:
            s = store.get_submission(row["id"])
            site = s["data"].get("site")
            if site:
                col = {"COMPLIANT": [47, 208, 138], "NON_COMPLIANT": [242, 84, 91], "NEEDS_OFFICER_REVIEW": [245, 165, 36]}.get(s["verdict"], [232, 245, 238])
                pts.append({"id": s["id"], "lat": site["lat"], "lng": site["lng"], "color": col, "scheme": s["scheme"], "result": VERDICT.get(s["verdict"], ("Checking",))[0],
                            "hub_lat": 31.5204, "hub_lng": 74.3587})
        layers = [
            pdk.Layer("ArcLayer", data=pts, get_source_position="[lng, lat]", get_target_position="[hub_lng, hub_lat]", get_source_color="color",
                      get_target_color=[142, 197, 255], get_width=2, get_height=0.4),
            pdk.Layer("ScatterplotLayer", data=pts, get_position="[lng, lat]", get_fill_color="color", get_radius=9000, radius_min_pixels=5, pickable=True),
        ]
        view = pdk.ViewState(latitude=30.6, longitude=70.5, zoom=4.4, pitch=45, bearing=-8)
        st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider="carto", map_style="dark",
                                 tooltip={"text": "{id}\n{scheme}\n{result}"}), height=430)
        st.caption(f"{len(pts)} sites checked · arcs run to the processing hub in Lahore · drag, scroll and right-drag to explore")

    st.subheader("Applications")
    if not subs:
        st.info("No applications yet. Check a plan, or load demo activity.")
    for s in subs[:20]:
        a, b, c, d = st.columns([1.4, 1.6, 1.2, 0.7])
        a.markdown(f"**{s['id']}**  \n<span class='nc-muted'>{html.escape(s['applicant'] or '')}{' · rev ' + str(s['revision']) if s['revision'] > 1 else ''}</span>", unsafe_allow_html=True)
        b.markdown(f"{s['authority']} · {s['declared_marla'] or '—'} marla  \n<span class='nc-muted'>{html.escape(s['scheme'] or '—')}</span>", unsafe_allow_html=True)
        c.markdown(badge(s["verdict"]) + f"<br><span class='nc-muted'>{STATUS.get(s['status'], s['status'])}</span>", unsafe_allow_html=True)
        if d.button("Open", key=f"open-{s['id']}"):
            open_app(s["id"])


def page_new():
    st.title("Check a plan")
    st.caption("Upload the drawing and the plot details. The agents read and measure it; the coded rules decide; an officer signs off.")
    samples = json.loads((SAMPLES / "samples.json").read_text())
    c1, c2 = st.columns([1.2, 1])
    with c1:
        st.subheader("Drawing")
        mode = st.radio("Source", ["Use a sample LDA plan", "Upload my drawing"], horizontal=True, label_visibility="collapsed")
        raw = name = None
        declared_default = 10.0
        if mode.startswith("Use"):
            pick = st.selectbox("Sample plan", samples, format_func=lambda s: f"{s['title']} ({s.get('format', 'dxf').upper()})")
            st.caption(pick["description"])
            p = _sample_path(pick["id"])
            raw, name, declared_default = p.read_bytes(), p.name, float(pick["declared_marla"])
            if p.suffix == ".png":
                st.image(raw, caption="Scanned sample (read by AI vision when a key is set)", width=320)
        else:
            up = st.file_uploader("DXF (recommended), PDF, PNG or JPG", type=["dxf", "pdf", "png", "jpg", "jpeg"])
            if up:
                raw, name = up.getvalue(), up.name
            with st.expander("How to prepare a DXF"):
                st.markdown("Draw in feet. Layers: **PLOT** (boundary), **ROAD** (road side line), **FLOOR_0 / FLOOR_1** (footprints), "
                            "**ROOM_0** (one closed polyline per room with its name inside), **WINDOW** (lines on walls), **META** (text `STOREYS=2`, `HEIGHT=30`).")
        st.subheader("Site location")
        sc = st.selectbox("Scheme or society", ["(no pin)"] + list(SCHEMES), index=1)
        site = None
        if sc != "(no pin)":
            auth, lat, lng = SCHEMES[sc]
            cc = st.columns(2)
            lat = cc[0].number_input("Latitude", value=lat, format="%.5f")
            lng = cc[1].number_input("Longitude", value=lng, format="%.5f")
            site = {"lat": lat, "lng": lng, "rotation": 0.0}
    with c2:
        st.subheader("Application details")
        with st.form("app"):
            applicant = st.text_input("Applicant or architect", value=st.session_state.get("user_name") or "Muhammad Safdar")
            default_auth = SCHEMES[sc][0] if sc != "(no pin)" else "LDA"
            auths = ["LDA", "CDA", "FDA", "RDA", "MDA"]
            authority = st.selectbox("Authority", auths, index=auths.index(default_auth), help="CDA/FDA/RDA/MDA use the LDA demo rules and always go to officer review.")
            scheme = st.text_input("Scheme", value=sc if sc != "(no pin)" else "")
            plot_no = st.text_input("Plot no.", value="123-B")
            marla = st.number_input("Declared plot size (marla)", min_value=1.0, value=declared_default, step=0.5)
            go = st.form_submit_button("Run pre-scrutiny", type="primary", use_container_width=True)
        if go:
            if not raw:
                st.error("Choose a drawing: upload a file or pick a sample.")
            else:
                with st.status("Agents are reading, measuring and checking the plan…", expanded=True) as stt:
                    sid = submit(raw, name, applicant, authority, scheme, plot_no, marla, site)
                    for e in store.get_submission(sid)["data"]["events"]:
                        st.write(f"**{e['agent']}** · {e['detail'][:140]}")
                    stt.update(label="Pre-scrutiny complete", state="complete")
                open_app(sid)


def page_application():
    subs = store.list_submissions()
    if not subs:
        st.info("No applications yet.")
        return
    ids = [s["id"] for s in subs]
    cur = st.session_state.get("app_id") if st.session_state.get("app_id") in ids else ids[0]
    sid = st.selectbox("Application", ids, index=ids.index(cur))
    st.session_state["app_id"] = sid
    s = store.get_submission(sid)
    d = s["data"]
    vd = d.get("verdict_detail") or {}
    st.markdown(f'<h1 style="margin-bottom:0">{sid}</h1>{badge(s["verdict"])} <span class="nc-muted">&nbsp;{html.escape(s["applicant"] or "")} · {s["authority"]} · '
                f'{html.escape(s["scheme"] or "")} · {s["declared_marla"] or "—"} marla · {STATUS.get(s["status"])}</span>', unsafe_allow_html=True)
    if s["parent_id"]:
        st.caption(f"Revision {s['revision']}, corrected from {s['parent_id']}")
    if s["status"] == "error":
        st.error(f"The drawing could not be read: {d.get('error')}")
        return
    findings = d.get("findings", [])
    issues = [f for f in findings if f["status"] != "PASS"]
    numbers = {f["rule_id"]: i + 1 for i, f in enumerate(issues)}
    headline = {"NON_COMPLIANT": f"{vd.get('fail_count')} mandatory rule(s) fail", "NEEDS_OFFICER_REVIEW": f"{vd.get('review_count')} item(s) need an officer's judgement",
                "COMPLIANT": f"All {vd.get('total')} checks pass"}.get(s["verdict"], "")
    left, right = st.columns([1.35, 1])
    with left:
        if d.get("plan"):
            t1, t2 = st.tabs(["Drawing", "Satellite"])
            with t1:
                show_fix = st.toggle("Show suggested-fix footprint", value=bool(d.get("fixed_plan"))) if d.get("fixed_plan") else False
                st.markdown(plan_svg(d["plan"], findings, numbers, d.get("fixed_plan") if show_fix else None, d.get("measurements"), d.get("decision")), unsafe_allow_html=True)
                st.caption("Red hatch = fails a rule · amber = officer to check · dashed green = footprint after the suggested fix · units: feet")
            with t2:
                site = dict(d.get("site") or {})
                if not site:
                    st.warning("No site pin. Choose a scheme to place the plot.")
                    sc = st.selectbox("Place in scheme", list(SCHEMES), key="place")
                    site = {"lat": SCHEMES[sc][1], "lng": SCHEMES[sc][2], "rotation": 0.0}
                rot = st.slider("Rotate drawing to match the road", 0, 359, int(site.get("rotation") or 0))
                site["rotation"] = float(rot)
                satellite_map(d["plan"], site, findings, d.get("fixed_plan"))
                if st.button("Save site and alignment"):
                    from app.geometry.location import check_site
                    d["site"] = site
                    d["site_check"] = check_site(site, s["authority"])
                    store.save_submission(s)
                    store.audit("SITE_ALIGNED", st.session_state.get("user_name") or "User", "officer" if st.session_state["role"].startswith("Authority") else "applicant",
                                sid, {"lat": site["lat"], "lng": site["lng"], "rotation": rot, "check": d["site_check"]["detail"]})
                    st.success(d["site_check"]["detail"])
        elif s["source_type"] == "raster":
            st.info("Scanned drawing attached for manual scrutiny (AI vision needs an API key).")
        if d.get("fix_validation"):
            fv, m, a = d["fix_validation"], d["measurements"], d["fix_validation"]["measurements_after"]
            with st.container(border=True):
                st.markdown(f"**A corrected layout passes the engine** · result after fix: {VERDICT[fv['verdict_after']][0]}, {len(fv['new_failures'])} new failures")
                st.table({"": ["Ground coverage", "Rear open space", "Ground floor area"],
                          "Now": [f"{m['coverage_ratio']*100:.1f}%", f"{m['rear_setback']:.1f} ft", f"{m['gf_area_sqft']:,.0f} sq ft"],
                          "After fix": [f"{a['coverage_ratio']*100:.1f}%", f"{a['rear_setback']:.1f} ft", f"{a['gf_area_sqft']:,.0f} sq ft"]})
                cc = st.columns(2)
                if cc[0].button("Apply fix and re-check", type="primary"):
                    with st.spinner("Agents re-checking the corrected plan…"):
                        open_app(apply_fix(sid, "geometric"))
                cc[1].download_button("Download corrected DXF", plan_to_dxf(d["fixed_plan"]), f"{sid}-corrected.dxf")
        for i, o in enumerate(d.get("design_fixes") or []):
            with st.container(border=True):
                st.markdown(f"**AI design option: {html.escape(o['title'])}** · " + ("✅ passes the engine" if o["valid"] else "❌ rejected by the engine"))
                st.caption(o.get("rationale", ""))
                if o["valid"]:
                    if st.button("Apply this design and re-check", key=f"design-{i}"):
                        with st.spinner("Re-checking…"):
                            open_app(apply_fix(sid, f"design-{i}"))
                else:
                    st.caption("; ".join(o["errors"][:3]) or f"Would break: {', '.join(o.get('new_failures') or [])}")
        if d.get("officer_brief"):
            with st.container(border=True):
                st.markdown(f"**Brief for the officer** <span class='nc-muted'>({d['officer_brief']['engine']})</span>", unsafe_allow_html=True)
                st.write(d["officer_brief"]["text"])
        officer_box(s)
    with right:
        st.markdown(f"### {headline}")
        st.caption(f"Decided by the deterministic engine v{d.get('engine_version')} against {d.get('pack_id')} v{d.get('pack_version')}.")
        tabs = st.tabs(["Findings", "Agents", "Explanation", "Ask the rules", "Report"])
        with tabs[0]:
            if not issues:
                st.success("Every rule checked passes. The application goes to the officer's fast lane.")
            for f in issues:
                col = RED if f["status"] == "FAIL" else SAFFRON
                fx = (d.get("fixes") or {}).get(f["rule_id"])
                st.markdown(f'<div class="nc-card"><b style="color:{col}">{numbers[f["rule_id"]]}. {html.escape(f["title"])}</b> '
                            f'<span style="float:right;color:{col}">{"Fail" if f["status"] == "FAIL" else "Review"}</span><br>'
                            f'<span class="nc-muted">{html.escape(f["clause"])}</span><br>Measured <b style="color:{col}">{html.escape(str(f.get("measured_display")))}</b> · allowed <b>{html.escape(str(f.get("allowed_display")))}</b>'
                            + (f'<br><span style="color:#E8F5EE">{"Officer check" if fx["type"] == "review" else "Fix"}: {html.escape(fx["text"])}</span>' if fx else "")
                            + ("" if f.get("verified", True) else '<br><span style="color:#F5A524;font-size:.8rem">Demo limit, to be verified against the gazetted regulation.</span>')
                            + "</div>", unsafe_allow_html=True)
            with st.expander(f"{len(findings) - len(issues)} passing checks"):
                for f in findings:
                    if f["status"] == "PASS":
                        st.write(f"✓ {f['title']}: {f.get('measured_display')} ({f.get('allowed_display')})")
        with tabs[1]:
            sv = d.get("supervisor") or {}
            st.caption("Agentic: Claude chose each step" if sv.get("mode") == "agentic" else "Fixed workflow (add an Anthropic key for agentic mode)")
            for e in d["events"]:
                if e["title"] == "Decides the next step":
                    st.markdown(f"🧠 *“{html.escape(e['detail'])}”*")
                else:
                    st.markdown(f"**{e['agent']}** · `{e['kind']}` · {e.get('ms', 0)} ms  \n{html.escape(e['detail'])}")
        with tabs[2]:
            ex = d.get("explanation")
            if ex:
                lang = st.radio("Language", ["English", "اردو"], horizontal=True, label_visibility="collapsed")
                blk = ex["en" if lang == "English" else "ur"]
                cls = "nc-urdu" if lang != "English" else ""
                st.markdown(f'<div class="{cls}"><p><b>{html.escape(blk["summary"])}</b></p>' + "".join(f"<p>• {html.escape(p)}</p>" for p in blk["points"]) + "</div>", unsafe_allow_html=True)
                speak_button(blk["summary"] + " " + " ".join(blk["points"]), key="ex")
            if d.get("objection_letter"):
                st.markdown("**Draft objection letter**")
                lt = st.radio("Letter language", ["English", "اردو"], horizontal=True, key="lt", label_visibility="collapsed")
                txt = d["objection_letter"]["en" if lt == "English" else "ur"]
                st.text_area("Letter", txt, height=260, label_visibility="collapsed")
                st.download_button("Download letter (.txt)", txt.encode("utf-8"), f"{sid}-objection-letter.txt")
        with tabs[3]:
            q = st.text_input("Ask about a rule or a finding", placeholder="How much rear space is required?")
            ql = st.radio("Answer in", ["English", "اردو"], horizontal=True, key="ql")
            if q:
                pack = store.latest_pack(d.get("pack_id", "lda-residential"))
                ans = language.answer(q, "ur" if ql != "English" else "en", pack, findings, d.get("band"))
                st.markdown(f'<div class="nc-card {"nc-urdu" if ql != "English" else ""}">{html.escape(ans["answer"]).replace(chr(10), "<br>")}</div>', unsafe_allow_html=True)
                if ans["citations"]:
                    st.caption("Sources: " + "; ".join(f"{c['rule_id']} ({c['clause']})" for c in ans["citations"]))
        with tabs[4]:
            st.download_button("Download pre-scrutiny report (PDF)", build_pdf(s), f"{sid}-report.pdf", "application/pdf", type="primary")
            for a in store.audit_list(sid, 40):
                st.caption(f"{a['ts']} · {a['action'].replace('_', ' ').lower()} · {a['actor']} · {a['hash'][:14]}…")


def officer_box(s: dict):
    d = s["data"]
    if d.get("decision"):
        dec = d["decision"]
        (st.success if dec["decision"] == "approve" else st.error)(
            f"**{dec['decision_label']}** by {dec['officer']} ({dec.get('designation') or 'Officer'}) · {dec['at']} · ref {dec['reference']}  \n{dec.get('remarks') or ''}")
        return
    if s["status"] != "awaiting_officer":
        return
    if not st.session_state["role"].startswith("Authority"):
        st.info("Waiting for the authority officer. Switch “Viewing as” to Authority officer in the sidebar to sign off.")
        return
    flagged = [f for f in d.get("findings", []) if f["status"] == "UNSURE"]
    with st.form("decide"):
        st.markdown("**Officer sign-off** · statutory decision, recorded in the audit trail")
        for c in (d.get("queue") or {}).get("checklist", []):
            st.caption(f"○ {c}")
        officer = st.text_input("Officer name", value=st.session_state.get("user_name") or "")
        designation = st.text_input("Designation", value="Building Inspector")
        reviewed = [f["rule_id"] for f in flagged if st.checkbox(f"{f['title']}: checked on the drawing", key=f"rv-{f['rule_id']}")]
        remarks = st.text_area("Remarks")
        override = st.text_area("Override reasons (only if approving despite objections)") if s["verdict"] == "NON_COMPLIANT" else ""
        a, b = st.columns(2)
        approve = a.form_submit_button("Approve plan", type="primary", use_container_width=True)
        ret = b.form_submit_button("Return with objections", use_container_width=True)
    if approve or ret:
        from app.main import Decision, decide

        try:
            decide(s["id"], Decision(officer=officer, designation=designation, decision="approve" if approve else "return",
                                     remarks=remarks, override_reason=override or "", reviewed_items=reviewed))
            st.rerun()
        except Exception as exc:  # noqa: BLE001
            st.error(getattr(exc, "detail", str(exc)))


def page_queue():
    st.title("Officer queue")
    st.caption("Applications routed after pre-scrutiny. Only an officer can approve or return a plan.")
    subs = [s for s in store.list_submissions() if s["status"] == "awaiting_officer"]
    cols = st.columns(3)
    for col, (v, title) in zip(cols, [("NEEDS_OFFICER_REVIEW", "Officer review"), ("NON_COMPLIANT", "Objections"), ("COMPLIANT", "Fast lane")]):
        items = [s for s in subs if s["verdict"] == v]
        col.subheader(f"{title} ({len(items)})")
        for s in items:
            with col.container(border=True):
                st.markdown(f"**{s['id']}** {badge(s['verdict'])}  \n<span class='nc-muted'>{s['authority']} · {html.escape(s['scheme'] or '—')}</span>", unsafe_allow_html=True)
                if st.button("Open", key=f"q-{s['id']}"):
                    open_app(s["id"])


def page_help():
    st.title("Live help")
    st.caption("Ask by text (or voice) in English or Urdu. The assistant answers with the rules and your application, and registers complaints.")
    lang = "ur" if st.radio("Language", ["English", "اردو"], horizontal=True) != "English" else "en"
    t1, t2 = st.tabs(["Ask a question", "File or check a complaint"])
    with t1:
        st.session_state.setdefault("help", [])
        for i, m in enumerate(st.session_state["help"]):
            with st.chat_message(m["role"], avatar="🧑" if m["role"] == "user" else "🎧"):
                urdu = any("\u0600" <= ch <= "\u06FF" for ch in m["content"])
                st.markdown(f'<div class="{"nc-urdu" if urdu else ""}">{html.escape(m["content"])}</div>', unsafe_allow_html=True)
                for a in m.get("actions", []):
                    st.success(f"Complaint **{a['id']}** registered") if a["type"] == "ticket" else st.caption(f"Application {a['id']}: {a.get('verdict')}")
                if m["role"] == "assistant":
                    speak_button(m["content"], key=f"sp{i}")
        voice_q = None
        if os.getenv("OPENAI_API_KEY") and hasattr(st, "audio_input"):
            audio = st.audio_input("Or record your question")
            if audio is not None and st.session_state.get("last_audio") != audio.getvalue()[:64]:
                st.session_state["last_audio"] = audio.getvalue()[:64]
                voice_q = transcribe(audio.getvalue(), lang)
        else:
            st.caption("🎙️ Voice input on Streamlit needs an OPENAI_API_KEY secret (speech-to-text). Replies can always be read aloud with 🔊 Listen.")
        q = st.chat_input("Type your question" if lang == "en" else "اپنا سوال لکھیں") or voice_q
        if q:
            st.session_state["help"].append({"role": "user", "content": q})
            with st.spinner("Assistant is answering…"):
                out = helpdesk.chat([{"role": m["role"], "content": m["content"]} for m in st.session_state["help"]], lang)
            store.audit("HELP_QUESTION", "Live Help Agent", "agent", None, {"question": q[:200], "engine": out["engine"], "channel": "streamlit"})
            st.session_state["help"].append({"role": "assistant", "content": out["reply"], "actions": out["actions"]})
            st.rerun()
    with t2:
        with st.form("complaint"):
            c = st.columns(2)
            name = c[0].text_input("Your name", value=st.session_state.get("user_name") or "")
            contact = c[1].text_input("Phone or email")
            c = st.columns(2)
            app_id = c[0].text_input("Application no. (optional)", placeholder="NC-…")
            cat = c[1].selectbox("Type", ["application", "technical", "officer", "fees", "other"])
            desc = st.text_area("What went wrong?")
            if st.form_submit_button("Submit complaint", type="primary"):
                if len(name.strip()) < 2 or len(contact.strip()) < 5 or len(desc.strip()) < 10:
                    st.error("Name, a phone or email, and a description of at least 10 characters are needed.")
                else:
                    t = helpdesk.create_ticket(name, contact, desc, cat, app_id, channel="form", lang=lang)
                    st.success(f"Complaint registered. Your reference is **{t['id']}**.")
        ref = st.text_input("Check a complaint", placeholder="HD-…")
        if ref:
            t = store.get_ticket(ref.strip().upper())
            if t:
                st.info(f"**{t['id']}** · {t['status'].replace('_', ' ')} · {t['history'][-1].get('note') or ''}")
            else:
                st.error("No complaint with that reference.")


def transcribe(audio: bytes, lang: str) -> str | None:
    import httpx

    try:
        base = os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1"
        r = httpx.post(f"{base}/audio/transcriptions", headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                       files={"file": ("q.wav", audio, "audio/wav")}, data={"model": "whisper-1", "language": "ur" if lang == "ur" else "en"}, timeout=60)
        r.raise_for_status()
        return r.json().get("text")
    except Exception as exc:  # noqa: BLE001
        st.warning(f"Voice could not be transcribed ({exc}). Please type your question.")
        return None


def page_helpdesk():
    st.title("Help desk")
    st.caption("Complaints from Live help. Every update is written to the audit trail.")
    tickets = store.list_tickets()
    f = st.radio("Show", ["open", "in_progress", "resolved", "all"], horizontal=True, format_func=lambda x: x.replace("_", " ").title())
    shown = tickets if f == "all" else [t for t in tickets if t["status"] == f]
    if not shown:
        st.info("No complaints here.")
    officer = st.session_state["role"].startswith("Authority")
    for t in shown:
        with st.expander(f"{t['id']} · {t['name']} · {t['status'].replace('_', ' ')} · {t['category']}"):
            st.write(t["description"])
            st.caption(f"Contact: {t['contact'] if officer else 'visible to officers'} · application {t['application_id'] or '—'} · via {t['channel']} · {t['created_at']}")
            for h in t["history"]:
                st.caption(f"• {h['status']} · {h['by']} · {h['at']} · {h.get('note', '')}")
            if officer:
                note = st.text_input("Note to the visitor", key=f"n-{t['id']}")
                c = st.columns(3)
                for col, (stt, label) in zip(c, [("in_progress", "Start working"), ("resolved", "Mark resolved"), ("open", "Reopen")]):
                    if col.button(label, key=f"{stt}-{t['id']}"):
                        from app.main import TicketUpdate, update_ticket
                        try:
                            update_ticket(t["id"], TicketUpdate(status=stt, officer=st.session_state.get("user_name") or "Officer", note=note))
                            st.rerun()
                        except Exception as exc:  # noqa: BLE001
                            st.error(getattr(exc, "detail", str(exc)))


def page_audit():
    st.title("Audit trail")
    st.caption("Every agent step, engine run, rule change and officer decision. Each entry's hash includes the previous one.")
    if st.button("Verify the chain", type="primary"):
        v = store.audit_verify()
        (st.success if v["valid"] else st.error)(f"Chain {'intact' if v['valid'] else 'broken at ' + str(v.get('broken_at_seq'))}: {v['checked']} entries verified. Head {v.get('head', '')[:24]}…")
    rows = store.audit_list(None, 300)
    st.dataframe([{"#": r["seq"], "time": r["ts"], "actor": r["actor"], "type": r["actor_type"], "action": r["action"].replace("_", " ").lower(),
                   "application": r["submission_id"] or "", "hash": r["hash"][:16]} for r in rows], use_container_width=True, hide_index=True)


def page_rules():
    st.title("Rule packs")
    pack = store.latest_pack("lda-residential")
    st.caption(f"{pack['title']} · version {pack['version']} · effective {pack['effective_date']}. Values without ✓ are demo placeholders to verify against the gazette.")
    from app.rules.engine import _fmt_rule

    table = []
    for r in pack["rules"]:
        row = {"Rule": r["title"], "Clause": r["clause"]}
        for b in pack["bands"]:
            v = r["limits"].get(b["id"])
            ok = r.get("verified") or b["id"] in r.get("verified_bands", [])
            row[b["label"]] = "n/a" if v is None else f"{_fmt_rule(r, v)}{' ✓' if ok else ''}"
        table.append(row)
    st.dataframe(table, use_container_width=True, hide_index=True)
    st.subheader("Draft rules from regulation text")
    txt = st.text_area("Paste a clause from the gazette", value="For residential plots of 10 marla the maximum ground coverage shall be 65% of the plot area.\nFor plots of 10 marla, the rear space shall be 7 feet.")
    if st.button("Draft rules"):
        res = rule_extractor.extract(txt, pack)
        for r in res["drafts"]:
            store.save_draft({"id": store.new_id("RD"), "created_at": store.now(), "pack_id": pack["id"], "status": "pending", "engine": res["engine"], **r})
        store.audit("RULES_DRAFTED", "Rule Extraction Agent", "agent", None, {"count": len(res["drafts"]), "engine": res["engine"]})
        st.success(f"{len(res['drafts'])} draft(s) by {res['engine']}")
    planner = st.session_state["role"].startswith("Town")
    for dft in store.list_drafts()[:20]:
        with st.container(border=True):
            st.markdown(f"**{dft['metric'].replace('_', ' ')} {dft['op']} {dft['value']}** · {dft['status']}  \n<span class='nc-muted'>“{html.escape(dft.get('source_text', ''))}”</span>", unsafe_allow_html=True)
            if dft["status"] == "pending" and planner:
                bands = st.multiselect("Applies to", [b["id"] for b in pack["bands"]], default=dft.get("band_ids") or [], key=f"b-{dft['id']}",
                                       format_func=lambda x: next(b["label"] for b in pack["bands"] if b["id"] == x))
                if st.button("Verify and publish", key=f"ap-{dft['id']}"):
                    from app.main import Verify, approve_draft
                    try:
                        out = approve_draft(dft["id"], Verify(planner=st.session_state.get("user_name") or "Planner", band_ids=bands))
                        st.success(f"Published in version {out['pack_version']}")
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        st.error(getattr(exc, "detail", str(exc)))
    if not planner:
        st.caption("Switch “Viewing as” to Town planner to verify drafts.")


sidebar()
PAGES = {
    "dashboard": st.Page(page_dashboard, title="Dashboard", icon="🌍", default=True),
    "new": st.Page(page_new, title="New check", icon="📐"),
    "application": st.Page(page_application, title="Applications", icon="📄"),
    "queue": st.Page(page_queue, title="Officer queue", icon="🗂️"),
    "help": st.Page(page_help, title="Live help", icon="🎧"),
    "helpdesk": st.Page(page_helpdesk, title="Help desk", icon="🛟"),
    "audit": st.Page(page_audit, title="Audit trail", icon="🔗"),
    "rules": st.Page(page_rules, title="Rule packs", icon="📚"),
}
st.navigation(list(PAGES.values())).run()
