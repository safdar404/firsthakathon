"""Supervisor Agent.

With an Anthropic key, the supervisor IS Claude using tools: it reads the situation, decides which
specialist agent to call next, writes the officer brief and (for non-compliant plans) the objection
letter. Guardrails keep it safe:
  * every tool checks its prerequisites (the engine cannot run before the drawing is measured, etc.);
  * only the deterministic `run_compliance_engine` tool can set the pre-scrutiny result;
  * a safety net runs any mandatory step Claude skipped, and logs that it did;
  * only an officer can approve or return the application.
Without a key (or with a non-Anthropic provider) the same tools run as a fixed workflow.
Every step goes to the submission timeline and the hash-chained audit trail.
"""
from __future__ import annotations

import json
import time
import traceback
from pathlib import Path

from .. import store
from ..geometry.dxf_reader import DXFReadError, read_dxf
from ..geometry.location import check_site
from ..geometry.measure import measure
from ..geometry.plan import PlanGraph
from ..rules.engine import ENGINE_VERSION, NEEDS_REVIEW, evaluate, verdict
from ..rules.remediation import remediate
from . import designer, language, llm, vision

MAX_TURNS = 16


class Step:
    def __init__(self, sub: dict, agent: str, kind: str, title: str, by: str = ""):
        self.sub, self.agent, self.kind, self.title, self.by = sub, agent, kind, title, by

    def __enter__(self):
        self.t0 = time.time()
        self.ev = {"agent": self.agent, "kind": self.kind, "title": self.title, "status": "running", "detail": "",
                   "started_at": store.now(), "called_by": self.by}
        self.sub["data"]["events"].append(self.ev)
        store.save_submission(self.sub)
        return self.ev

    def __exit__(self, exc_type, exc, tb):
        self.ev["ms"] = int((time.time() - self.t0) * 1000)
        if exc:
            self.ev["status"] = "error"
            self.ev["detail"] = str(exc)
        elif self.ev["status"] == "running":
            self.ev["status"] = "done"
        store.save_submission(self.sub)
        store.audit(f"AGENT_{self.agent.upper().replace(' ', '_')}", self.agent, "agent" if self.kind != "deterministic" else "engine",
                    self.sub["id"], {"status": self.ev["status"], "detail": self.ev["detail"], "ms": self.ev["ms"], "called_by": self.by})
        return False


class Ctx:
    """Shared state the tools work on."""

    def __init__(self, sub: dict, raw: bytes | None, plan_json: dict | None, by: str):
        self.sub, self.d, self.raw, self.plan_json, self.by = sub, sub["data"], raw, plan_json, by
        self.pack = None
        self.plan: PlanGraph | None = None
        self.m: dict | None = None
        self.extra: list[dict] = []
        self.done: set[str] = set()
        self.read_failed = False


# ---------------------------------------------------------------- tools (each is one specialist agent)
def t_intake(c: Ctx, _=None) -> dict:
    sub, d = c.sub, c.d
    with Step(sub, "Intake Agent", "rules", "Validate application and select rule pack", c.by) as ev:
        c.pack = store.latest_pack("lda-residential")
        d["scope_flag"] = sub["authority"] != "LDA"
        d["pack_id"], d["pack_version"], d["engine_version"] = c.pack["id"], c.pack["version"], ENGINE_VERSION
        ev["detail"] = (f"No verified rule pack for {sub['authority']} yet; checking against the LDA demo pack and flagging for officer review."
                        if d["scope_flag"] else
                        f"Rule pack {c.pack['id']} v{c.pack['version']} · declared {sub['declared_marla'] or '—'} marla · file SHA-256 {sub['file_sha256'][:12]}…")
        if d["scope_flag"]:
            c.extra.append({"rule_id": "AUTH-01", "base_rule": "AUTH-01", "title": f"No verified rule pack for {sub['authority']}",
                            "clause": "Rule pack coverage", "status": "UNSURE", "severity": "review", "measured_display": "LDA demo pack used",
                            "allowed_display": f"{sub['authority']} rule pack", "confidence": 1.0, "highlight": [], "verified": True,
                            "note": f"Checked against LDA rules as a proxy. An officer must apply {sub['authority']} bye-laws."})
    c.done.add("intake")
    return {"rule_pack": f"{c.pack['id']} v{c.pack['version']}", "authority": sub["authority"], "scope_flag": d["scope_flag"],
            "source_type": sub["source_type"], "declared_marla": sub["declared_marla"]}


def t_location(c: Ctx, _=None) -> dict:
    with Step(c.sub, "Location Agent", "geo", "Verify the site against the authority's area", c.by) as ev:
        sc = check_site(c.d.get("site"), c.sub["authority"])
        c.d["site_check"] = sc
        ev["detail"] = sc["detail"]
        if sc["status"] != "NONE":
            c.extra.append({"rule_id": "LOC-01", "base_rule": "LOC-01", "title": "Site lies inside the authority's area",
                            "clause": "Jurisdiction (approximate boundary)", "status": sc["status"], "severity": "review",
                            "measured_display": f"{c.d['site']['lat']:.5f}, {c.d['site']['lng']:.5f}", "allowed_display": f"inside {c.sub['authority']} area",
                            "confidence": 0.9, "highlight": [], "verified": True, "note": sc["detail"]})
    c.done.add("location")
    return {"status": sc["status"], "detail": sc["detail"]}


def t_read(c: Ctx, _=None) -> dict:
    sub = c.sub
    with Step(sub, "Drawing Reader Agent", "parser", "Read the drawing into a plan graph", c.by) as ev:
        if c.plan_json is not None:
            c.plan = PlanGraph(**c.plan_json)
            ev["detail"] = "Corrected plan revision loaded (generated by a fix agent)."
        elif sub["source_type"] == "dxf":
            c.plan = read_dxf(c.raw)
            ev["detail"] = (f"{len(c.plan.floors)} floor(s), {len(c.plan.rooms)} rooms, {len(c.plan.windows)} windows; "
                            f"confidence {c.plan.extraction_confidence:.2f}" + (f"; {len(c.plan.warnings)} warning(s)" if c.plan.warnings else ""))
        else:
            ev["kind"] = "llm"
            ext = Path(sub["file_name"]).suffix.lower()
            try:
                c.plan, meta = vision.read_plan(c.raw, ext)
                ev["detail"] = (f"Scan read by AI vision ({meta['provider']}:{meta['model']}): {len(c.plan.rooms)} rooms, "
                                f"{len(c.plan.windows)} windows, model confidence {meta.get('model_confidence')}. Results go to officer review.")
            except llm.LLMUnavailable:
                c.read_failed = True
                ev["status"] = "skipped"
                ev["detail"] = "Scanned drawing and no vision model configured: sent to an officer with the original file."
            except Exception as exc:  # noqa: BLE001
                c.read_failed = True
                ev["status"] = "skipped"
                ev["detail"] = f"The vision model could not read this scan reliably ({str(exc)[:160]}). Sent to an officer."
        if c.plan is not None:
            c.d["plan"] = c.plan.model_dump()
    c.done.add("read")
    if c.plan is None:
        return {"read": False, "reason": ev["detail"]}
    return {"read": True, "source": c.plan.source, "floors": len(c.plan.floors), "rooms": [r.name for r in c.plan.rooms],
            "windows": len(c.plan.windows), "warnings": c.plan.warnings}


def t_measure(c: Ctx, _=None) -> dict:
    if "read" not in c.done:
        return {"error": "Call read_drawing first."}
    if c.plan is None:
        return {"error": "There is no readable drawing to measure; run the compliance engine to record that, then route to an officer."}
    with Step(c.sub, "Geometry Agent", "deterministic", "Measure plot, footprint, setbacks and rooms", c.by) as ev:
        c.m = measure(c.plan, c.pack["marla_sqft"], c.sub["declared_marla"])
        c.d["measurements"] = c.m
        m = c.m
        ev["detail"] = (f"Plot {m['plot_area_sqft']:,.0f} sq ft ({m['plot_marla']} marla) · coverage {m['coverage_ratio'] * 100:.1f}% · "
                        f"FAR {m['far']:.2f} · front {m['front_setback']:.1f} ft · rear {m['rear_setback']:.1f} ft")
    c.done.add("measure")
    return {k: c.m[k] for k in ("plot_area_sqft", "plot_marla", "coverage_ratio", "far", "front_setback", "rear_setback", "side_setback", "storeys", "height_ft")}


def t_engine(c: Ctx, _=None) -> dict:
    sub, d = c.sub, c.d
    if c.plan is not None and "measure" not in c.done:
        return {"error": "Call measure_geometry first."}
    if c.plan is None and "read" not in c.done:
        return {"error": "Call read_drawing first."}
    with Step(sub, "Compliance Engine", "deterministic", "Run coded rules (no AI in this step)", c.by) as ev:
        if c.plan is None:
            d["band"] = None
            d["findings"] = c.extra + [{
                "rule_id": "INPUT-01", "base_rule": "INPUT-01", "title": "Drawing could not be measured automatically",
                "clause": "Pre-scrutiny input requirements", "status": "UNSURE", "severity": "review",
                "measured_display": sub["source_type"].upper(), "allowed_display": "DXF, or a scan with written dimensions",
                "confidence": 0.0, "highlight": [], "verified": True}]
        else:
            res = evaluate(c.plan, c.m, c.pack)
            d["band"] = res["band"]
            findings = res["findings"]
            if c.plan.source == "vision":
                # scans can never be auto-rejected: a fail read from a scan is a "likely fail" for the officer
                for f in findings:
                    if f["status"] == "FAIL":
                        f["status"] = "UNSURE"
                        f["note"] = "Likely fail, read from a scanned drawing. Confirm on the drawing."
                findings.append({"rule_id": "INPUT-02", "base_rule": "INPUT-02", "title": "Measurements read from a scan by AI vision",
                                 "clause": "Pre-scrutiny input requirements", "status": "UNSURE", "severity": "review",
                                 "measured_display": "scan", "allowed_display": "officer confirms dimensions", "confidence": 0.8,
                                 "highlight": [], "verified": True, "note": "Confirm the key dimensions on the scanned drawing."})
            d["findings"] = findings + c.extra
        d["verdict_detail"] = verdict(d["findings"])
        sub["verdict"] = d["verdict_detail"]["verdict"]
        vd = d["verdict_detail"]
        ev["detail"] = (f"{vd['total']} checks · {vd['pass_count']} pass · {vd['fail_count']} fail · {vd['review_count']} need review "
                        f"→ {sub['verdict'].replace('_', ' ').title()}")
    c.done.add("engine")
    return {"verdict": sub["verdict"], "fail": vd["fail_count"], "review": vd["review_count"], "pass": vd["pass_count"],
            "issues": [{"rule": f["title"], "status": f["status"], "measured": f.get("measured_display"), "allowed": f.get("allowed_display")}
                       for f in d["findings"] if f["status"] != "PASS"]}


def t_fixes(c: Ctx, _=None) -> dict:
    sub, d = c.sub, c.d
    if "engine" not in c.done:
        return {"error": "Call run_compliance_engine first."}
    d.setdefault("fixes", {})
    d.setdefault("changes", [])
    d.setdefault("fixed_plan", None)
    d.setdefault("fix_validation", None)
    d.setdefault("design_fixes", [])
    if sub["verdict"] == "COMPLIANT" or not d.get("band") or c.plan is None:
        c.done.add("fixes")
        return {"skipped": "Nothing to fix."}
    out: dict = {}
    with Step(sub, "Remediation Agent", "planner", "Find the smallest geometric change that fixes setbacks and coverage", c.by) as ev:
        r = remediate(c.plan, c.m, c.pack, d["band"], d["findings"], c.m["plot_marla"])
        d["fixes"], d["changes"] = r["fixes"], r["changes"]
        if r["fixed_plan"] is not None:
            m2 = measure(r["fixed_plan"], c.pack["marla_sqft"], sub["declared_marla"])
            e2 = evaluate(r["fixed_plan"], m2, c.pack)
            v2 = verdict(e2["findings"] + [f for f in c.extra])
            before = {f["rule_id"]: f["status"] for f in d["findings"]}
            new_fails = [f["rule_id"] for f in e2["findings"] if f["status"] == "FAIL" and before.get(f["rule_id"]) == "PASS"]
            d["fixed_plan"] = r["fixed_plan"].model_dump()
            d["fix_validation"] = {"verdict_after": v2["verdict"], "new_failures": new_fails,
                                   "measurements_after": {k: m2[k] for k in ("coverage_ratio", "far", "front_setback", "rear_setback", "gf_area_sqft")}}
            ev["detail"] = f"Geometric fix re-checked by the engine: result after fix would be {v2['verdict'].replace('_', ' ').title()}; {len(new_fails)} new failures."
            out["geometric_fix"] = {"verdict_after": v2["verdict"], "new_failures": new_fails}
        else:
            ev["detail"] = f"{len(r['fixes'])} item(s) need a design change or an officer check; no geometric fix applies."
    if any(f["status"] == "FAIL" and f.get("base_rule") in designer.ROOM_RULES for f in d["findings"]):
        with Step(sub, "Design-Fix Agent", "llm", "Propose room-level design changes, each re-checked by the engine", c.by) as ev:
            try:
                res = designer.propose(c.plan, c.m, c.pack, d["band"], d["findings"], sub["declared_marla"])
                d["design_fixes"] = res["options"]
                ok = [o for o in res["options"] if o["valid"]]
                ev["detail"] = (f"{len(res['options'])} design option(s) from {res['engine']}; {len(ok)} pass the engine re-check"
                                + (f" (best: {ok[0]['title']})." if ok else "."))
                out["design_options"] = [{"title": o["title"], "valid": o["valid"], "fixed": o.get("fixed"), "errors": o["errors"]} for o in res["options"]]
            except llm.LLMUnavailable:
                ev["status"] = "skipped"
                ev["detail"] = "No language model configured; room problems get written fix instructions only."
            except Exception as exc:  # noqa: BLE001
                ev["status"] = "skipped"
                ev["detail"] = f"Design proposals could not be produced ({str(exc)[:160]})."
    c.done.add("fixes")
    out["written_fixes"] = {k: v["text"] for k, v in list(d["fixes"].items())[:8]}
    return out


def t_explain(c: Ctx, _=None) -> dict:
    if "engine" not in c.done:
        return {"error": "Call run_compliance_engine first."}
    d = c.d
    with Step(c.sub, "Explainer Agent", "llm", "Explain the result in English and Urdu", c.by) as ev:
        plot_info = {"marla": (d.get("measurements") or {}).get("plot_marla"), "band": (d.get("band") or {}).get("label")}
        d["explanation"] = language.explain(d["verdict_detail"], d["findings"], d.get("fixes", {}), plot_info)
        ev["detail"] = f"Generated with {d['explanation']['engine']} (result unchanged)."
    c.done.add("explain")
    return {"summary_en": d["explanation"]["en"]["summary"]}


def t_brief(c: Ctx, args: dict | None = None) -> dict:
    if "engine" not in c.done:
        return {"error": "Call run_compliance_engine first."}
    with Step(c.sub, "Supervisor Agent", "llm", "Write the officer brief", c.by) as ev:
        text = (args or {}).get("brief")
        if text:
            c.d["officer_brief"] = {"text": str(text)[:1500], "engine": f"{llm.provider()}:{llm.model_name()} (supervisor)"}
        else:
            t, eng = language.officer_brief(c.sub, c.d)
            c.d["officer_brief"] = {"text": t, "engine": eng}
        ev["detail"] = c.d["officer_brief"]["text"][:220]
    c.done.add("brief")
    return {"saved": True}


def t_letter(c: Ctx, args: dict | None = None) -> dict:
    if "engine" not in c.done:
        return {"error": "Call run_compliance_engine first."}
    if c.sub["verdict"] != "NON_COMPLIANT":
        return {"error": "An objection letter is only drafted for a non-compliant result."}
    with Step(c.sub, "Supervisor Agent", "llm", "Draft the objection letter (English and Urdu)", c.by) as ev:
        a = args or {}
        if a.get("letter_en") and a.get("letter_ur"):
            c.d["objection_letter"] = {"en": str(a["letter_en"])[:6000], "ur": str(a["letter_ur"])[:6000], "engine": f"{llm.provider()}:{llm.model_name()} (supervisor)"}
        else:
            letter, eng = language.objection_letter(c.sub, c.d)
            c.d["objection_letter"] = {**letter, "engine": eng}
        ev["detail"] = f"Draft ready ({c.d['objection_letter']['engine']}); the officer reviews it before it is sent."
    c.done.add("letter")
    return {"saved": True}


def t_route(c: Ctx, _=None) -> dict:
    if "engine" not in c.done:
        return {"error": "Call run_compliance_engine first."}
    sub, d = c.sub, c.d
    with Step(sub, "Routing Agent", "rules", "Route to the officer queue", c.by) as ev:
        sat = "Compare the drawing with satellite imagery of the site"
        d["queue"] = {
            "COMPLIANT": {"lane": "fast", "priority": "normal", "sla_days": 3, "checklist": [sat, "Confirm ownership and NOC documents", "Sign off the pre-scrutiny report"]},
            "NON_COMPLIANT": {"lane": "objections", "priority": "normal", "sla_days": 7, "checklist": [sat, "Review automated objections and the draft letter", "Return to applicant, or override with written reasons"]},
            NEEDS_REVIEW: {"lane": "manual", "priority": "high", "sla_days": 5, "checklist": [sat, "Check every flagged item on the drawing", "Record a decision on each flagged item"]},
        }[sub["verdict"]]
        sub["status"] = "awaiting_officer"
        ev["detail"] = f"Lane: {d['queue']['lane']} · priority {d['queue']['priority']} · SLA {d['queue']['sla_days']} working days."
    c.done.add("route")
    return {"lane": d["queue"]["lane"]}


TOOLS = {
    "intake_application": (t_intake, "Validate the application and select the rule pack. Call first.", {}),
    "check_location": (t_location, "Check the site pin against the authority's area.", {}),
    "read_drawing": (t_read, "Read the uploaded drawing (DXF, or a scan via vision) into a plan graph.", {}),
    "measure_geometry": (t_measure, "Measure plot, footprint, setbacks, FAR and rooms. Needs read_drawing.", {}),
    "run_compliance_engine": (t_engine, "Run the deterministic coded rules. ONLY this tool sets the pre-scrutiny result.", {}),
    "find_fixes": (t_fixes, "For a non-compliant or unsure result: geometric fixes plus room-level design proposals, each re-checked by the engine.", {}),
    "explain_result": (t_explain, "Write the English and Urdu explanation for the applicant.", {}),
    "write_officer_brief": (t_brief, "Save a 3-4 sentence brief for the officer: result, key issues with numbers, recommended action. Never say approved.",
                            {"brief": {"type": "string"}}),
    "draft_objection_letter": (t_letter, "Only for NON_COMPLIANT: save a formal objection letter listing each failing rule, clause, measured vs allowed and the required change, in English and Urdu.",
                               {"letter_en": {"type": "string"}, "letter_ur": {"type": "string"}}),
    "route_to_officer": (t_route, "Put the application in the officer queue. Call last.", {}),
}


def _tool_specs() -> list[dict]:
    specs = []
    for name, (_, desc, props) in TOOLS.items():
        specs.append({"name": name, "description": desc,
                      "input_schema": {"type": "object", "properties": props, "required": list(props.keys())}})
    return specs


SUPERVISOR_SYSTEM = (
    "You are the Supervisor Agent of NaqshaCheck, an automated pre-scrutiny system for house plans in Pakistan. "
    "Run the application end to end by calling tools: intake, location, read the drawing, measure, run the compliance engine, "
    "find fixes when something fails or is unsure, explain the result, write the officer brief, draft an objection letter only when the "
    "result is NON_COMPLIANT, and finally route to the officer. Think briefly before each call (one sentence). "
    "You never decide compliance yourself: the compliance engine does. You never approve: the officer does. "
    "Use only numbers returned by the tools in the brief and the letter."
)


def _record_thought(c: Ctx, text: str) -> None:
    text = text.strip()
    if not text:
        return
    ev = {"agent": "Supervisor Agent", "kind": "llm", "title": "Decides the next step", "status": "done", "detail": text[:400],
          "started_at": store.now(), "ms": 0, "called_by": ""}
    c.d["events"].append(ev)
    store.save_submission(c.sub)


def run_agentic(c: Ctx) -> dict:
    """Claude chooses the tool order. Returns stats."""
    messages: list = [{"role": "user", "content": json.dumps({
        "application": c.sub["id"], "authority": c.sub["authority"], "file": c.sub["file_name"], "source_type": c.sub["source_type"],
        "declared_marla": c.sub["declared_marla"], "site_pin": bool(c.d.get("site")), "revision": c.sub.get("revision", 1)})}]
    turns = 0
    while turns < MAX_TURNS:
        turns += 1
        resp = llm.chat_tools(SUPERVISOR_SYSTEM, messages, _tool_specs())
        blocks = resp.get("content", [])
        thought = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        _record_thought(c, thought)
        calls = [b for b in blocks if b.get("type") == "tool_use"]
        messages.append({"role": "assistant", "content": blocks})
        if not calls:
            break
        results = []
        for call in calls:
            fn = TOOLS.get(call["name"], (None,))[0]
            try:
                out = fn(c, call.get("input") or {}) if fn else {"error": f"Unknown tool {call['name']}"}
            except DXFReadError:
                raise
            except Exception as exc:  # noqa: BLE001
                out = {"error": str(exc)[:300]}
            results.append({"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(out, default=str)[:6000]})
        messages.append({"role": "user", "content": results})
        if "route" in c.done:
            break
    return {"turns": turns}


MANDATORY = ["intake", "location", "read", "measure", "engine", "fixes", "explain", "brief", "letter", "route"]
STEP_FN = {"intake": t_intake, "location": t_location, "read": t_read, "measure": t_measure, "engine": t_engine,
           "fixes": t_fixes, "explain": t_explain, "brief": t_brief, "letter": t_letter, "route": t_route}


def _needed(c: Ctx, step: str) -> bool:
    if step == "measure":
        return c.plan is not None
    if step == "letter":
        return c.sub.get("verdict") == "NON_COMPLIANT"
    return True


def run_fixed(c: Ctx, safety_net: bool = False) -> list[str]:
    ran = []
    for step in MANDATORY:
        if step in c.done or not _needed(c, step):
            continue
        STEP_FN[step](c, None)
        ran.append(step)
    return ran


def run(sid: str, raw: bytes | None, plan_json: dict | None = None) -> None:
    sub = store.get_submission(sid)
    d = sub["data"]
    agentic = llm.supports_tools()
    c = Ctx(sub, raw, plan_json, by=f"Supervisor Agent ({llm.model_name()})" if agentic else "Supervisor (fixed workflow)")
    d["supervisor"] = {"mode": "agentic" if agentic else "fixed", "model": llm.model_name() if agentic else None, "safety_net": []}
    try:
        if agentic:
            try:
                stats = run_agentic(c)
                d["supervisor"]["turns"] = stats["turns"]
            except llm.LLMUnavailable as exc:
                d["supervisor"]["mode"] = "fixed"
                d["supervisor"]["fallback_reason"] = str(exc)[:200]
                _record_thought(c, f"Claude was unreachable ({str(exc)[:120]}); continuing with the fixed workflow.")
            missed = run_fixed(c)
            if missed and d["supervisor"]["mode"] == "agentic":
                d["supervisor"]["safety_net"] = missed
                _record_thought(c, f"Safety net ran steps the agent skipped: {', '.join(missed)}.")
        else:
            run_fixed(c)
        store.audit("PRE_SCRUTINY_COMPLETE", "Supervisor Agent", "agent", sid, {
            "verdict": sub["verdict"], "pack": f"{d['pack_id']}@{d['pack_version']}", "engine": ENGINE_VERSION, "mode": d["supervisor"]["mode"],
            "file_sha256": sub["file_sha256"], "unverified_rules_used": d["verdict_detail"].get("unverified_rules_used", []),
            "safety_net": d["supervisor"]["safety_net"]})
    except DXFReadError as exc:
        sub["status"] = "error"
        d["error"] = str(exc)
        store.audit("PRE_SCRUTINY_FAILED", "Supervisor Agent", "agent", sid, {"error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        sub["status"] = "error"
        d["error"] = f"{exc}"
        d["trace"] = traceback.format_exc()[-2000:]
        store.audit("PRE_SCRUTINY_FAILED", "Supervisor Agent", "agent", sid, {"error": str(exc)})
    store.save_submission(sub)


def system_info() -> dict:
    return {"llm_provider": llm.provider(), "llm_model": llm.model_name(), "engine_version": ENGINE_VERSION,
            "supervisor_mode": "agentic" if llm.supports_tools() else "fixed"}
