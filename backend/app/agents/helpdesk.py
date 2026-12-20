"""Live Help Agent: answers visitors' questions and registers complaints.

With an Anthropic key, Claude answers using tools (look up an application, search the rule
pack, read the app guide, file a complaint). Otherwise a deterministic fallback answers from
the same sources. The assistant never approves plans and never invents fees, laws or timelines.
"""
from __future__ import annotations

import json
import re

from .. import store
from . import language, llm

FAQ = {
    "check_plan": ("How do I check my plan?",
                   "Open 'New check', pin your plot on the satellite map, upload a DXF (or a scan/PDF) or pick a sample, enter the declared size in marla, and press 'Run pre-scrutiny'. The agents read and measure the drawing and the rules engine gives a result in seconds.",
                   "‘نیا چیک’ کھولیں، سیٹلائٹ نقشے پر اپنا پلاٹ لگائیں، DXF یا اسکین اپ لوڈ کریں، مرلہ میں رقبہ لکھیں اور ‘Run pre-scrutiny’ دبائیں۔ چند سیکنڈ میں نتیجہ آ جائے گا۔"),
    "results": ("What do the results mean?",
                "Compliant: every rule checked passes. Non-compliant: at least one mandatory rule fails; each problem shows the clause, measured and allowed values and a fix. Needs officer review: the system could not decide (missing data, a scanned drawing, or a value right at the limit), so an officer checks it.",
                "Compliant: تمام قواعد پورے۔ Non-compliant: کم از کم ایک لازمی قاعدہ پورا نہیں، ہر مسئلے کے ساتھ حل دیا گیا ہے۔ Needs officer review: نظام فیصلہ نہیں کر سکا، افسر جانچے گا۔"),
    "non_compliant": ("My plan is non-compliant. What now?",
                      "Open your application and read each finding. If a 'suggested fix' or a design option is shown, press 'Apply and re-check' to get a corrected revision, or ask your architect to revise the drawing and submit it again. The officer can also return the plan with an objection letter.",
                      "اپنی درخواست کھولیں اور ہر نکتہ پڑھیں۔ اگر ‘suggested fix’ دیا گیا ہے تو ‘Apply and re-check’ دبائیں، یا اپنے آرکیٹیکٹ سے نقشہ درست کروا کر دوبارہ جمع کروائیں۔"),
    "approval": ("Does NaqshaCheck approve my plan?",
                 "No. NaqshaCheck is an automated pre-scrutiny tool. Building-plan approval is a statutory decision made only by the authority's officer, who approves or returns every application.",
                 "نہیں۔ یہ خودکار پری اسکروٹنی ہے۔ نقشے کی منظوری صرف متعلقہ اتھارٹی کا افسر دیتا ہے۔"),
    "timeline": ("How long does the officer take?",
                 "In this system the officer queue targets 3 working days for compliant plans, 5 for plans needing review and 7 for plans with objections. These are the app's queue targets, not legal deadlines; the authority's own procedures apply.",
                 "اس نظام میں افسر کا ہدف: Compliant کے لیے 3، ریویو کے لیے 5 اور اعتراض والے نقشوں کے لیے 7 کام کے دن۔ یہ قانونی مدت نہیں۔"),
    "dxf": ("How do I prepare a DXF?",
            "Draw in feet and use these layers: PLOT (plot boundary), ROAD (line on the road side), FLOOR_0/FLOOR_1 (footprint per floor), ROOM_0 (one closed polyline per room with its name inside), WINDOW (lines on walls) and META (text like STOREYS=2 and HEIGHT=30).",
            "نقشہ فٹ میں بنائیں اور یہ لیئرز استعمال کریں: PLOT، ROAD، FLOOR_0، ROOM_0، WINDOW اور META۔"),
    "scans": ("Can I upload a scanned plan?",
              "Yes. Scans and PDFs are read by AI vision when it is enabled. Measurements read from a scan are always confirmed by an officer, so a scan is never rejected automatically.",
              "جی ہاں۔ اسکین اور PDF کو AI پڑھتا ہے، لیکن اسکین سے لی گئی پیمائش ہمیشہ افسر تصدیق کرتا ہے۔"),
    "complaint": ("How are complaints handled?",
                  "Tell me your name, a phone number or email and what went wrong, and I register a complaint with a reference number. It goes to the help desk officer, who updates its status.",
                  "اپنا نام، فون یا ای میل اور مسئلہ بتائیں، میں شکایت درج کر کے ریفرنس نمبر دوں گا۔ ہیلپ ڈیسک افسر اس پر کارروائی کرے گا۔"),
    "privacy": ("What happens to my drawing?",
                "Your file is stored with its SHA-256 fingerprint, and every step (agents, engine, officer) is written to a tamper-evident audit trail.",
                "آپ کی فائل محفوظ کی جاتی ہے اور ہر قدم آڈٹ ٹریل میں درج ہوتا ہے۔"),
}

KEYWORDS = {
    "check_plan": ["how", "submit", "upload", "check", "start", "kaise", "کیسے", "جمع"],
    "results": ["mean", "result", "compliant", "review", "matlab", "مطلب", "نتیجہ"],
    "non_compliant": ["non-compliant", "noncompliant", "rejected", "fail", "fix", "objection", "اعتراض", "مسترد"],
    "approval": ["approve", "approval", "manzoori", "منظوری"],
    "timeline": ["long", "days", "time", "when", "kitna waqt", "وقت", "دن"],
    "dxf": ["dxf", "layer", "autocad", "cad"],
    "scans": ["scan", "pdf", "photo", "image", "jpg", "png", "تصویر"],
    "complaint": ["complain", "complaint", "shikayat", "شکایت", "problem", "issue", "not working", "error"],
    "privacy": ["privacy", "data", "safe", "secure", "محفوظ"],
}

APP_ID = re.compile(r"\bNC-[0-9A-F]{8}\b", re.I)


# ---------------------------------------------------------------- tools
def tool_lookup_application(application_id: str) -> dict:
    s = store.get_submission(str(application_id).strip().upper())
    if not s:
        return {"found": False, "message": f"No application {application_id} was found."}
    d = s["data"]
    issues = [{"rule": f["title"], "status": f["status"], "measured": f.get("measured_display"), "allowed": f.get("allowed_display"),
               "fix": (d.get("fixes") or {}).get(f["rule_id"], {}).get("text")} for f in d.get("findings", []) if f["status"] != "PASS"]
    dec = d.get("decision")
    return {
        "found": True, "id": s["id"], "revision": s["revision"], "authority": s["authority"], "scheme": s["scheme"],
        "status": s["status"], "pre_scrutiny_result": s["verdict"], "issues": issues[:8],
        "officer_lane": (d.get("queue") or {}).get("lane"), "queue_target_working_days": (d.get("queue") or {}).get("sla_days"),
        "officer_decision": {"decision": dec["decision_label"], "remarks": dec.get("remarks"), "at": dec["at"]} if dec else None,
        "automatic_fix_available": bool(d.get("fixed_plan")) or any(o.get("valid") for o in d.get("design_fixes") or []),
    }


def tool_search_rules(query: str, plot_marla: float | None = None) -> dict:
    pack = store.latest_pack("lda-residential")
    from ..rules.engine import _fmt_rule, band_for

    band = band_for(pack, float(plot_marla)) if plot_marla else None
    q = language._tokens(query)
    hits = []
    for r in pack["rules"]:
        text = " ".join([r["id"], r["title"], r["metric"], r.get("rationale", ""), " ".join(r.get("applies_to", []))]).lower()
        score = sum(1 for t in q if t in text)
        if score:
            limits = {b["label"]: ("≤ " if r["op"] == "<=" else "≥ ") + _fmt_rule(r, r["limits"][b["id"]]) for b in pack["bands"] if b["id"] in r["limits"]}
            hits.append((score, {"rule": r["title"], "clause": r["clause"], "explanation": r.get("rationale", ""),
                                 "limit_for_your_plot": limits.get(band["label"]) if band else None, "limits_by_plot_size": limits,
                                 "demo_value": not r.get("verified", False)}))
    hits.sort(key=lambda x: -x[0])
    return {"rule_pack": f"{pack['title']} v{pack['version']}", "results": [h for _, h in hits[:3]],
            "note": "Limits marked demo_value are hackathon placeholders to be verified against the gazetted regulations."}


def tool_app_guide(topic: str) -> dict:
    t = FAQ.get(topic)
    return {"topic": topic, "question": t[0], "answer": t[1]} if t else {"topics": list(FAQ)}


def tool_file_complaint(name: str, contact: str, description: str, category: str = "other", application_id: str = "", lang: str = "en") -> dict:
    if len((name or "").strip()) < 2 or len((contact or "").strip()) < 5 or len((description or "").strip()) < 10:
        return {"filed": False, "message": "Name, a phone number or email, and a description of at least 10 characters are needed."}
    t = create_ticket(name, contact, description, category, application_id, channel="assistant", lang=lang)
    return {"filed": True, "reference": t["id"], "status": t["status"], "message": "Complaint registered and sent to the help desk officer."}


def create_ticket(name: str, contact: str, description: str, category: str = "other", application_id: str = "", channel: str = "form", lang: str = "en") -> dict:
    cat = category if category in ("application", "technical", "officer", "fees", "other") else "other"
    app = (application_id or "").strip().upper()
    t = {"id": store.new_id("HD"), "created_at": store.now(), "status": "open", "name": name.strip()[:80], "contact": contact.strip()[:120],
         "category": cat, "application_id": app if APP_ID.fullmatch(app) else "", "description": description.strip()[:2000],
         "channel": channel, "lang": lang, "history": [{"at": store.now(), "status": "open", "by": "system", "note": "Complaint registered"}]}
    store.save_ticket(t)
    store.audit("COMPLAINT_REGISTERED", t["name"], "applicant", t["application_id"] or None,
                {"ticket": t["id"], "category": cat, "channel": channel})
    return t


TOOLS = {
    "lookup_application": (lambda a: tool_lookup_application(a.get("application_id", "")),
                           "Look up an application by its number (format NC-XXXXXXXX): status, result, issues, fixes, officer decision.",
                           {"application_id": {"type": "string"}}, ["application_id"]),
    "search_rules": (lambda a: tool_search_rules(a.get("query", ""), a.get("plot_marla")),
                     "Search the building rules (coverage, FAR, front/rear/side space, height, storeys, room sizes, windows). Give plot_marla to get the limit for that plot size.",
                     {"query": {"type": "string"}, "plot_marla": {"type": "number"}}, ["query"]),
    "app_guide": (lambda a: tool_app_guide(a.get("topic", "")),
                  f"How to use NaqshaCheck. Topics: {', '.join(FAQ)}.",
                  {"topic": {"type": "string", "enum": list(FAQ)}}, ["topic"]),
    "file_complaint": (lambda a: tool_file_complaint(a.get("name", ""), a.get("contact", ""), a.get("description", ""), a.get("category", "other"),
                                                     a.get("application_id", ""), a.get("lang", "en")),
                       "Register a complaint ONLY after the visitor has given their name, a phone number or email, and what went wrong. Returns a reference number.",
                       {"name": {"type": "string"}, "contact": {"type": "string"}, "description": {"type": "string"},
                        "category": {"type": "string", "enum": ["application", "technical", "officer", "fees", "other"]},
                        "application_id": {"type": "string"}, "lang": {"type": "string", "enum": ["en", "ur"]}},
                       ["name", "contact", "description"]),
}


def _specs():
    return [{"name": n, "description": d, "input_schema": {"type": "object", "properties": p, "required": req}} for n, (_, d, p, req) in TOOLS.items()]


SYSTEM = (
    "You are the live help assistant of NaqshaCheck, an automated pre-scrutiny service for house plans in Pakistan "
    "(Lahore Development Authority rules first). Help visitors: explain how to use the app and what results mean, look up "
    "their application, answer rule questions with the clause, and register complaints. "
    "Use the tools for facts; never invent fees, laws, phone numbers, deadlines or rule values. Never say a plan is approved "
    "unless lookup_application shows the officer approved it. Approval is only by the authority's officer. "
    "To file a complaint, first ask for name, phone or email and the problem if missing, then call file_complaint and give the reference. "
    "Be warm and brief: 1-4 short sentences, plain words, suitable for reading aloud; no markdown tables. "
    "Reply in the visitor's language: Urdu in Urdu script if they write Urdu or Roman Urdu or if the language setting is ur, otherwise English."
)


def _agentic(messages: list[dict], lang: str) -> dict:
    convo = [{"role": m["role"], "content": str(m["content"])[:2000]} for m in messages[-12:] if m.get("role") in ("user", "assistant") and m.get("content")]
    if not convo or convo[0]["role"] != "user":
        convo = [{"role": "user", "content": "Hello"}] + convo
    convo[-1] = {"role": "user", "content": f"[language setting: {lang}] {convo[-1]['content']}"} if convo[-1]["role"] == "user" else convo[-1]
    actions, cites = [], []
    for _ in range(5):
        resp = llm.chat_tools(SYSTEM, convo, _specs(), max_tokens=700)
        blocks = resp.get("content", [])
        calls = [b for b in blocks if b.get("type") == "tool_use"]
        convo.append({"role": "assistant", "content": blocks})
        if not calls:
            text = " ".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            return {"reply": text, "actions": actions, "citations": cites, "engine": f"anthropic:{llm.model_name()}"}
        results = []
        for c in calls:
            fn = TOOLS.get(c["name"], (None,))[0]
            args = dict(c.get("input") or {})
            if c["name"] == "file_complaint":
                args.setdefault("lang", lang)
            out = fn(args) if fn else {"error": "unknown tool"}
            if c["name"] == "file_complaint" and out.get("filed"):
                actions.append({"type": "ticket", "id": out["reference"], "status": out["status"]})
            if c["name"] == "lookup_application" and out.get("found"):
                actions.append({"type": "application", "id": out["id"], "verdict": out["pre_scrutiny_result"], "status": out["status"]})
            if c["name"] == "search_rules":
                cites += [{"rule": r["rule"], "clause": r["clause"]} for r in out.get("results", [])]
            results.append({"type": "tool_result", "tool_use_id": c["id"], "content": json.dumps(out, ensure_ascii=False, default=str)[:5000]})
        convo.append({"role": "user", "content": results})
    return {"reply": "Sorry, I could not finish that. Please try again or use the complaint form.", "actions": actions, "citations": cites,
            "engine": f"anthropic:{llm.model_name()}"}


def _fallback(messages: list[dict], lang: str) -> dict:
    q = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
    low = q.lower()
    ur = lang == "ur"
    m = APP_ID.search(q)
    if m:
        a = tool_lookup_application(m.group(0))
        if not a["found"]:
            return {"reply": a["message"] if not ur else f"درخواست {m.group(0).upper()} نہیں ملی۔", "actions": [], "citations": [], "engine": "offline"}
        res = (a["pre_scrutiny_result"] or "checking").replace("_", " ").lower()
        status = a["status"].replace("_", " ")
        if ur:
            text = f"درخواست {a['id']}: نتیجہ {res}، حالت {status}۔ " + (f"{len(a['issues'])} نکات قابلِ توجہ ہیں۔" if a["issues"] else "")
        else:
            text = f"Application {a['id']} (revision {a['revision']}): pre-scrutiny result {res}; status {status}. " + (
                f"{len(a['issues'])} item(s) need attention, starting with {a['issues'][0]['rule']} ({a['issues'][0]['measured']} vs {a['issues'][0]['allowed']})." if a["issues"] else "")
            if a["officer_decision"]:
                text += f" Officer decision: {a['officer_decision']['decision']}."
        return {"reply": text.strip(), "actions": [{"type": "application", "id": a["id"], "verdict": a["pre_scrutiny_result"], "status": a["status"]}],
                "citations": [], "engine": "offline"}
    scores = {k: sum(1 for w in ws if w in low) for k, ws in KEYWORDS.items()}
    rule_words = ["coverage", "far", "rear", "front", "side", "height", "storey", "floor", "room", "kitchen", "window", "setback", "space",
                  "کوریج", "پیچھے", "سامنے", "اونچائی", "منزل", "کمرہ", "کچن", "کھڑکی"]
    if any(w in low for w in rule_words) and scores.get("complaint", 0) == 0:
        marla = re.search(r"(\d+(?:\.\d+)?)\s*(marla|مرلہ|kanal|کنال)", low)
        mm = float(marla.group(1)) * (20 if marla and marla.group(2) in ("kanal", "کنال") else 1) if marla else None
        r = tool_search_rules(q, mm)
        if mm:  # only rules that apply to the visitor's plot size
            r["results"] = [h for h in r["results"] if h["limit_for_your_plot"]] or r["results"]
        if r["results"]:
            parts = []
            for h in r["results"][:2]:
                lim = h["limit_for_your_plot"] or "; ".join(f"{k}: {v}" for k, v in list(h["limits_by_plot_size"].items())[:4])
                parts.append(f"{h['rule']} [{h['clause']}]: {lim}." if not ur else f"{h['rule']} [{h['clause']}]: {lim}۔")
            tail = "" if mm else (" Tell me your plot size in marla for the exact limit." if not ur else " درست حد کے لیے اپنا رقبہ مرلہ میں بتائیں۔")
            return {"reply": " ".join(parts) + tail, "actions": [], "citations": [{"rule": h["rule"], "clause": h["clause"]} for h in r["results"][:2]], "engine": "offline"}
    best = max(scores, key=lambda k: scores[k]) if any(scores.values()) else None
    if best:
        _, en, urtxt = FAQ[best]
        extra = (" You can also use the 'File a complaint' form below." if not ur else " آپ نیچے ‘شکایت درج کریں’ فارم بھی استعمال کر سکتے ہیں۔") if best == "complaint" else ""
        return {"reply": (urtxt if ur else en) + extra, "actions": [], "citations": [], "engine": "offline"}
    return {"reply": ("I can explain results, look up an application (give its NC- number), answer rule questions, or register a complaint. What do you need?"
                      if not ur else "میں نتائج سمجھا سکتا ہوں، درخواست کی حالت بتا سکتا ہوں (NC- نمبر دیں)، قواعد بتا سکتا ہوں یا شکایت درج کر سکتا ہوں۔"),
            "actions": [], "citations": [], "engine": "offline"}


def chat(messages: list[dict], lang: str = "en") -> dict:
    if llm.supports_tools():
        try:
            return _agentic(messages, lang)
        except llm.LLMUnavailable:
            pass
    return _fallback(messages, lang)
