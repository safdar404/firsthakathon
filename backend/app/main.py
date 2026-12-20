"""NaqshaCheck AI — HTTP API (FastAPI). Also serves the built frontend for one-container deploys."""
from __future__ import annotations

import copy
import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dotenv import load_dotenv

# Load keys from .env (repo root or backend/) before anything reads the environment.
for _env in (Path(__file__).resolve().parents[2] / ".env", Path(__file__).resolve().parents[1] / ".env"):
    if _env.exists():
        load_dotenv(_env, override=False)

from . import store  # noqa: E402
from .agents import language, orchestrator, rule_extractor  # noqa: E402
from .report import build_pdf, plan_to_dxf  # noqa: E402
from .rules.engine import load_builtin_packs  # noqa: E402

ROOT = Path(__file__).resolve().parent
SAMPLES = ROOT / "samples"
UPLOADS = store.DB_PATH.parent / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
FRONTEND = Path(os.getenv("FRONTEND_DIST") or ROOT.parent.parent / "frontend" / "dist")

def seed() -> None:
    for p in load_builtin_packs():
        if store.latest_pack(p["id"]) is None:
            store.save_pack(p)
            store.audit("RULE_PACK_LOADED", "system", "system", None, {"pack": p["id"], "version": p["version"]})
    if not (SAMPLES / "samples.json").exists():
        from .samples.make_samples import main as make

        make()


@asynccontextmanager
async def lifespan(_app):
    seed()
    yield


app = FastAPI(title="NaqshaCheck AI", version="1.0.0", lifespan=lifespan,
              description="Agentic pre-scrutiny of house plans against Pakistani building regulations.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ system
@app.get("/api/health")
def health():
    return {"ok": True, **orchestrator.system_info()}


@app.get("/api/stats")
def stats():
    subs = store.list_submissions()
    by_v: dict[str, int] = {}
    by_s: dict[str, int] = {}
    for s in subs:
        by_v[s["verdict"] or "PENDING"] = by_v.get(s["verdict"] or "PENDING", 0) + 1
        by_s[s["status"]] = by_s.get(s["status"], 0) + 1
    return {"total": len(subs), "by_verdict": by_v, "by_status": by_s, "audit": store.audit_verify(), **orchestrator.system_info()}


# ------------------------------------------------------------------ samples
@app.get("/api/samples")
def samples():
    return json.loads((SAMPLES / "samples.json").read_text())


def _sample_path(sid: str) -> Path | None:
    for ext in (".dxf", ".png", ".jpg", ".pdf"):
        p = SAMPLES / f"{Path(sid).name}{ext}"
        if p.exists():
            return p
    return None


@app.get("/api/samples/{sid}.{ext}")
def sample_file(sid: str, ext: str):
    p = _sample_path(sid)
    if not p:
        raise HTTPException(404, "sample not found")
    return FileResponse(p, filename=p.name)


# ------------------------------------------------------------------ submissions
def _new_submission(**kw) -> dict:
    return {
        "id": store.new_id("NC"),
        "created_at": store.now(),
        "status": "processing",
        "verdict": None,
        "revision": 1,
        "parent_id": None,
        **kw,
        "data": {"events": []},
    }


@app.post("/api/submissions")
async def create_submission(
    background: BackgroundTasks,
    applicant: str = Form("Applicant"),
    authority: str = Form("LDA"),
    scheme: str = Form(""),
    plot_no: str = Form(""),
    declared_marla: Optional[float] = Form(None),
    sample_id: Optional[str] = Form(None),
    lat: Optional[float] = Form(None),
    lng: Optional[float] = Form(None),
    rotation: Optional[float] = Form(0.0),
    file: Optional[UploadFile] = File(None),
):
    if sample_id:
        p = _sample_path(sample_id)
        if not p:
            raise HTTPException(404, "sample not found")
        raw, name = p.read_bytes(), p.name
    elif file is not None:
        raw, name = await file.read(), file.filename or "upload"
        if len(raw) > 25 * 1024 * 1024:
            raise HTTPException(413, "File larger than 25 MB")
    else:
        raise HTTPException(400, "Upload a drawing or choose a sample")
    ext = Path(name).suffix.lower()
    source = {".dxf": "dxf", ".json": "json"}.get(ext, "raster" if ext in (".png", ".jpg", ".jpeg", ".pdf", ".webp") else None)
    if source is None:
        raise HTTPException(415, "Supported: .dxf (recommended), .pdf, .png, .jpg")
    sha = hashlib.sha256(raw).hexdigest()
    sub = _new_submission(applicant=applicant, authority=authority, scheme=scheme, plot_no=plot_no, declared_marla=declared_marla,
                          file_name=name, file_sha256=sha, source_type=source)
    if lat is not None and lng is not None:
        sub["data"]["site"] = {"lat": lat, "lng": lng, "rotation": rotation or 0.0}
    (UPLOADS / f"{sub['id']}{ext}").write_bytes(raw)
    store.save_submission(sub)
    store.audit("APPLICATION_SUBMITTED", applicant or "Applicant", "applicant", sub["id"],
                {"file": name, "sha256": sha, "authority": authority, "declared_marla": declared_marla})
    plan_json = json.loads(raw) if source == "json" else None
    background.add_task(orchestrator.run, sub["id"], raw, plan_json)
    return {"id": sub["id"]}


@app.get("/api/submissions")
def list_submissions():
    return store.list_submissions()


@app.get("/api/submissions/{sid}")
def get_submission(sid: str):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    s["data"].pop("trace", None)
    return s


@app.post("/api/submissions/{sid}/apply-fix")
def apply_fix(sid: str, background: BackgroundTasks, option: str = "geometric"):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    if option == "geometric":
        plan = s["data"].get("fixed_plan")
        label = "geometric fix"
    elif option.startswith("design-"):
        opts = s["data"].get("design_fixes") or []
        i = int(option.split("-", 1)[1]) if option.split("-", 1)[1].isdigit() else -1
        if not (0 <= i < len(opts)) or not opts[i].get("valid"):
            raise HTTPException(400, "That design option is not available or did not pass the engine re-check")
        plan = opts[i]["plan"]
        label = f"design option: {opts[i]['title']}"
    else:
        raise HTTPException(400, "option must be geometric or design-N")
    if not plan:
        raise HTTPException(400, "No automatic fix available for this submission")
    raw = json.dumps(plan).encode()
    sub = _new_submission(
        applicant=s["applicant"], authority=s["authority"], scheme=s["scheme"], plot_no=s["plot_no"], declared_marla=s["declared_marla"],
        file_name=f"{Path(s['file_name']).stem}-rev{s['revision'] + 1}.json", file_sha256=hashlib.sha256(raw).hexdigest(), source_type="json",
    )
    sub["parent_id"], sub["revision"] = sid, s["revision"] + 1
    if s["data"].get("site"):
        sub["data"]["site"] = s["data"]["site"]
    store.save_submission(sub)
    store.audit("FIX_APPLIED", s["applicant"] or "Applicant", "applicant", sub["id"], {"from": sid, "fix": label, "changes": s["data"].get("changes") if option == "geometric" else None})
    background.add_task(orchestrator.run, sub["id"], None, plan)
    return {"id": sub["id"]}


class Decision(BaseModel):
    officer: str = Field(min_length=3)
    designation: str = ""
    decision: str  # approve | return
    remarks: str = ""
    override_reason: str = ""
    reviewed_items: list[str] = []


@app.post("/api/submissions/{sid}/decision")
def decide(sid: str, body: Decision):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    if s["status"] != "awaiting_officer":
        raise HTTPException(409, f"Application is '{s['status']}', not awaiting an officer")
    if body.decision not in ("approve", "return"):
        raise HTTPException(400, "decision must be approve or return")
    d = s["data"]
    flagged = [f["rule_id"] for f in d.get("findings", []) if f["status"] == "UNSURE"]
    override = False
    if body.decision == "approve":
        if s["verdict"] == "NEEDS_OFFICER_REVIEW":
            missing = [x for x in flagged if x not in body.reviewed_items]
            if missing:
                raise HTTPException(422, f"Record a check for every flagged item before approving: {', '.join(missing)}")
        if s["verdict"] == "NON_COMPLIANT":
            if len(body.override_reason.strip()) < 20:
                raise HTTPException(422, "Approving a non-compliant plan is an override: give written reasons (20+ characters)")
            override = True
    if body.decision == "return" and not body.remarks.strip() and s["verdict"] != "NON_COMPLIANT":
        raise HTTPException(422, "Give remarks when returning an application")
    ref = f"{s['authority']}-PS-{s['id'][3:]}-{store.now()[:10].replace('-', '')}"
    d["decision"] = {
        "decision": body.decision,
        "decision_label": "Approved" if body.decision == "approve" else "Returned with objections",
        "officer": body.officer,
        "designation": body.designation,
        "remarks": body.remarks,
        "override": override,
        "override_reason": body.override_reason if override else "",
        "reviewed_items": body.reviewed_items,
        "at": store.now(),
        "reference": ref,
        "pre_scrutiny_verdict": s["verdict"],
    }
    s["status"] = "approved" if body.decision == "approve" else "returned"
    store.save_submission(s)
    store.audit("OFFICER_OVERRIDE" if override else ("OFFICER_APPROVED" if body.decision == "approve" else "OFFICER_RETURNED"),
                body.officer, "officer", sid,
                {"designation": body.designation, "remarks": body.remarks, "override_reason": body.override_reason if override else "",
                 "reviewed_items": body.reviewed_items, "pre_scrutiny_verdict": s["verdict"], "reference": ref})
    return s


class SiteIn(BaseModel):
    lat: float
    lng: float
    rotation: float = 0.0
    actor: str = "Officer"


@app.post("/api/submissions/{sid}/site")
def set_site(sid: str, body: SiteIn):
    """Save the plot's position and rotation on the satellite image (officer site verification)."""
    from .geometry.location import check_site

    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    s["data"]["site"] = {"lat": body.lat, "lng": body.lng, "rotation": body.rotation % 360}
    s["data"]["site_check"] = check_site(s["data"]["site"], s["authority"])
    store.save_submission(s)
    store.audit("SITE_ALIGNED", body.actor, "officer" if body.actor != "Applicant" else "applicant", sid,
                {"lat": round(body.lat, 6), "lng": round(body.lng, 6), "rotation": round(body.rotation % 360, 1), "check": s["data"]["site_check"]["detail"]})
    return s


class Chat(BaseModel):
    question: str
    lang: str = "en"


@app.post("/api/submissions/{sid}/chat")
def chat(sid: str, body: Chat):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    pack = store.latest_pack(s["data"].get("pack_id", "lda-residential"))
    out = language.answer(body.question, body.lang, pack, s["data"].get("findings", []), s["data"].get("band"))
    store.audit("ASSISTANT_QUESTION", "Rules Assistant", "agent", sid, {"question": body.question[:300], "engine": out["engine"]})
    return out


@app.get("/api/submissions/{sid}/report.pdf")
def report(sid: str):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    return Response(build_pdf(s), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{sid}-report.pdf"'})


@app.get("/api/submissions/{sid}/fixed.dxf")
def fixed_dxf(sid: str):
    s = store.get_submission(sid)
    if not s or not s["data"].get("fixed_plan"):
        raise HTTPException(404, "no corrected plan")
    return Response(plan_to_dxf(s["data"]["fixed_plan"]), media_type="application/dxf",
                    headers={"Content-Disposition": f'attachment; filename="{sid}-corrected.dxf"'})


@app.get("/api/submissions/{sid}/original")
def original(sid: str):
    s = store.get_submission(sid)
    if not s:
        raise HTTPException(404, "not found")
    for p in UPLOADS.glob(f"{sid}.*"):
        return FileResponse(p, filename=s["file_name"])
    raise HTTPException(404, "file not stored")


# ------------------------------------------------------------------ activity (globe + live feed)
@app.get("/api/activity")
def activity():
    points = []
    for row in store.list_submissions()[:300]:
        s = store.get_submission(row["id"])
        site = s["data"].get("site")
        if site:
            points.append({"id": s["id"], "lat": site["lat"], "lng": site["lng"], "verdict": s["verdict"], "status": s["status"],
                           "authority": s["authority"], "scheme": s["scheme"], "created_at": s["created_at"]})
    events = store.audit_list(None, 25)
    durations = []
    for row in store.list_submissions()[:100]:
        s = store.get_submission(row["id"])
        ms = sum(e.get("ms", 0) for e in s["data"].get("events", []))
        if ms:
            durations.append(ms)
    return {"points": points, "events": events, "avg_ms": round(sum(durations) / len(durations)) if durations else None}


DEMO_SITES = [
    ("LDA", "Johar Town", 31.4697, 74.2728), ("LDA", "DHA Phase 6", 31.4720, 74.4570), ("LDA", "Bahria Town", 31.3700, 74.1850),
    ("LDA", "Gulberg III", 31.5120, 74.3450), ("LDA", "Model Town", 31.4830, 74.3260), ("LDA", "Wapda Town", 31.4300, 74.2650),
    ("LDA", "Valencia Town", 31.4050, 74.2450), ("CDA", "F-11", 33.6830, 72.9880), ("CDA", "G-13", 33.6500, 72.9600),
    ("FDA", "Madina Town", 31.4300, 73.1100), ("RDA", "Satellite Town", 33.6380, 73.0700), ("MDA", "Gulgasht", 30.2200, 71.4800),
]


@app.post("/api/demo/seed")
def demo_seed():
    """Creates labelled demo applications across Pakistan so the dashboard and globe have activity."""
    import random

    samples_list = [x for x in json.loads((SAMPLES / "samples.json").read_text()) if x.get("format", "dxf") == "dxf"]
    created = []
    rnd = random.Random()
    for i, (auth, scheme, la, lo) in enumerate(DEMO_SITES):
        smp = samples_list[i % len(samples_list)]
        raw = (SAMPLES / f"{smp['id']}.dxf").read_bytes()
        sub = _new_submission(applicant="Demo applicant", authority=auth, scheme=scheme, plot_no=f"{rnd.randint(10, 999)}-{rnd.choice('ABCDEF')}",
                              declared_marla=smp["declared_marla"], file_name=f"{smp['id']}.dxf", file_sha256=hashlib.sha256(raw).hexdigest(), source_type="dxf")
        sub["data"]["site"] = {"lat": la + rnd.uniform(-0.004, 0.004), "lng": lo + rnd.uniform(-0.004, 0.004), "rotation": 0.0}
        sub["data"]["demo"] = True
        store.save_submission(sub)
        store.audit("APPLICATION_SUBMITTED", "Demo applicant", "applicant", sub["id"], {"file": sub["file_name"], "demo": True, "authority": auth})
        orchestrator.run(sub["id"], raw, None)
        created.append(sub["id"])
    return {"created": created}


# ------------------------------------------------------------------ live help desk
class HelpMsg(BaseModel):
    role: str
    content: str


class HelpChat(BaseModel):
    messages: list[HelpMsg] = Field(min_length=1, max_length=40)
    lang: str = "en"


@app.post("/api/help/chat")
def help_chat(body: HelpChat):
    from .agents import helpdesk

    msgs = [m.model_dump() for m in body.messages]
    out = helpdesk.chat(msgs, "ur" if body.lang == "ur" else "en")
    store.audit("HELP_QUESTION", "Live Help Agent", "agent", None,
                {"question": msgs[-1]["content"][:200], "engine": out["engine"], "actions": [a["type"] for a in out["actions"]]})
    return out


class TicketIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    contact: str = Field(min_length=5, max_length=120)
    description: str = Field(min_length=10, max_length=2000)
    category: str = "other"
    application_id: str = ""
    lang: str = "en"


@app.post("/api/help/tickets")
def create_ticket(body: TicketIn):
    from .agents import helpdesk

    return helpdesk.create_ticket(body.name, body.contact, body.description, body.category, body.application_id, channel="form", lang=body.lang)


@app.get("/api/help/tickets")
def list_tickets():
    return store.list_tickets()


@app.get("/api/help/tickets/{tid}")
def get_ticket(tid: str):
    t = store.get_ticket(tid.upper())
    if not t:
        raise HTTPException(404, "ticket not found")
    return {k: v for k, v in t.items() if k != "contact"}  # public view hides contact details


class TicketUpdate(BaseModel):
    status: str
    officer: str = Field(min_length=3)
    note: str = ""


@app.post("/api/help/tickets/{tid}/status")
def update_ticket(tid: str, body: TicketUpdate):
    t = store.get_ticket(tid)
    if not t:
        raise HTTPException(404, "ticket not found")
    if body.status not in ("open", "in_progress", "resolved"):
        raise HTTPException(400, "status must be open, in_progress or resolved")
    if body.status == "resolved" and len(body.note.strip()) < 5:
        raise HTTPException(422, "Write a short resolution note")
    t["status"] = body.status
    t["history"].append({"at": store.now(), "status": body.status, "by": body.officer, "note": body.note.strip()[:1000]})
    store.save_ticket(t)
    store.audit("COMPLAINT_UPDATED", body.officer, "officer", t.get("application_id") or None, {"ticket": tid, "status": body.status, "note": body.note[:200]})
    return t


# ------------------------------------------------------------------ audit
@app.get("/api/audit")
def audit(submission_id: Optional[str] = None, limit: int = 300):
    return store.audit_list(submission_id, limit)


@app.get("/api/audit/verify")
def audit_verify():
    return store.audit_verify()


# ------------------------------------------------------------------ rule packs
@app.get("/api/rulepacks")
def rulepacks():
    return [{**p, "versions": store.pack_versions(p["id"])} for p in store.all_latest_packs()]


class ExtractIn(BaseModel):
    text: str = Field(min_length=20)
    pack_id: str = "lda-residential"


@app.post("/api/rules/extract")
def extract(body: ExtractIn):
    pack = store.latest_pack(body.pack_id)
    res = rule_extractor.extract(body.text, pack)
    out = []
    for r in res["drafts"]:
        dft = {"id": store.new_id("RD"), "created_at": store.now(), "pack_id": body.pack_id, "status": "pending", "engine": res["engine"], **r}
        store.save_draft(dft)
        out.append(dft)
    store.audit("RULES_DRAFTED", "Rule Extraction Agent", "agent", None, {"count": len(out), "engine": res["engine"]})
    return {"drafts": out, "engine": res["engine"]}


@app.get("/api/rules/drafts")
def drafts():
    return store.list_drafts()


class Verify(BaseModel):
    planner: str = Field(min_length=3)
    band_ids: list[str] = []
    value: Optional[float] = None
    clause: str = ""


METRIC_RULE = {"coverage_ratio": "LDA-COV-01", "far": "LDA-FAR-01", "front_setback": "LDA-FRONT-01", "rear_setback": "LDA-REAR-01",
               "side_setback": "LDA-SIDE-01", "height_ft": "LDA-HT-01", "storeys": "LDA-STOREY-01"}


@app.post("/api/rules/drafts/{did}/approve")
def approve_draft(did: str, body: Verify):
    dft = store.get_draft(did)
    if not dft or dft["status"] != "pending":
        raise HTTPException(404, "pending draft not found")
    bands = body.band_ids or dft.get("band_ids") or []
    if not bands:
        raise HTTPException(422, "Choose the size band(s) this rule applies to")
    value = body.value if body.value is not None else dft["value"]
    pack = copy.deepcopy(store.latest_pack(dft["pack_id"]))
    rid = METRIC_RULE[dft["metric"]]
    rule = next((r for r in pack["rules"] if r["id"] == rid), None)
    if rule is None:
        raise HTTPException(400, "No rule for that metric in this pack")
    old = {b: rule["limits"].get(b) for b in bands}
    for b in bands:
        rule["limits"][b] = value
    rule["verified_bands"] = sorted(set(rule.get("verified_bands", [])) | set(bands))
    if body.clause:
        rule["clause"] = body.clause
    n = len(store.pack_versions(pack["id"]))
    pack["version"] = f"{pack['version'].split('+')[0]}+r{n}"
    store.save_pack(pack)
    dft.update({"status": "approved", "approved_by": body.planner, "approved_at": store.now(), "applied_value": value, "band_ids": bands,
                "pack_version": pack["version"]})
    store.save_draft(dft)
    store.audit("RULE_VERIFIED_AND_PUBLISHED", body.planner, "planner", None,
                {"draft": did, "rule": rid, "bands": bands, "old": old, "new": value, "pack_version": pack["version"], "source_text": dft.get("source_text", "")[:300]})
    return {"draft": dft, "pack_version": pack["version"]}


@app.post("/api/rules/drafts/{did}/reject")
def reject_draft(did: str, body: Verify):
    dft = store.get_draft(did)
    if not dft:
        raise HTTPException(404, "not found")
    dft.update({"status": "rejected", "approved_by": body.planner, "approved_at": store.now()})
    store.save_draft(dft)
    store.audit("RULE_DRAFT_REJECTED", body.planner, "planner", None, {"draft": did})
    return dft


# ------------------------------------------------------------------ frontend (single-container deploy)
if FRONTEND.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        f = FRONTEND / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(FRONTEND / "index.html")
