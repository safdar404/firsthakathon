"""Language agents: Explainer (EN/UR summaries) and Rules Assistant (cited Q&A).

Both ground every statement in the engine's findings or the rule pack; the LLM only
rewrites them in plain language. Template fallbacks keep working with no API key.
"""
from __future__ import annotations

import json
import re

from . import llm

UR_TITLES = {
    "LDA-SIZE-01": "اعلان کردہ اور نقشے کا رقبہ",
    "LDA-COV-01": "زمینی کوریج",
    "LDA-FAR-01": "فلور ایریا ریشو (FAR)",
    "LDA-FRONT-01": "سامنے کی بلڈنگ لائن",
    "LDA-REAR-01": "پچھلی کھلی جگہ",
    "LDA-SIDE-01": "سائیڈ کی کھلی جگہ",
    "LDA-HT-01": "عمارت کی اونچائی",
    "LDA-STOREY-01": "منزلوں کی تعداد",
    "LDA-ROOM-AREA-01": "کمرے کا کم از کم رقبہ",
    "LDA-ROOM-WIDTH-01": "کمرے کی کم از کم چوڑائی",
    "LDA-KITCHEN-01": "کچن کا کم از کم رقبہ",
    "LDA-VENT-01": "کمرے میں کھڑکی",
}

UR_VERDICT = {
    "COMPLIANT": "نقشہ تمام جانچے گئے قواعد پر پورا اترتا ہے۔ یہ خودکار پری اسکروٹنی ہے؛ حتمی منظوری متعلقہ افسر دے گا۔",
    "NON_COMPLIANT": "نقشہ {n} لازمی قواعد پر پورا نہیں اترتا۔ نیچے دی گئی تبدیلیاں کر کے دوبارہ جمع کروائیں۔",
    "NEEDS_OFFICER_REVIEW": "خودکار جانچ کسی حتمی نتیجے پر نہیں پہنچ سکی۔ {n} نکات افسر کے جائزے کے لیے بھیجے گئے ہیں۔",
}

EN_VERDICT = {
    "COMPLIANT": "The plan meets every rule that was checked. This is an automated pre-scrutiny; the final approval is given by the authority's officer.",
    "NON_COMPLIANT": "The plan does not meet {n} mandatory rule(s). Make the changes below and resubmit.",
    "NEEDS_OFFICER_REVIEW": "The automated check could not reach a firm result on {n} item(s), so they have been sent to an officer for review.",
}


def _template(verdict: dict, findings: list[dict], fixes: dict) -> dict:
    v = verdict["verdict"]
    n = verdict["fail_count"] if v == "NON_COMPLIANT" else verdict["review_count"]
    bad = [f for f in findings if f["status"] != "PASS"]
    en_lines, ur_lines = [], []
    for f in bad:
        fx = fixes.get(f["rule_id"], {}).get("text", "")
        en_lines.append(f"{f['title']}: measured {f['measured_display']}, allowed {f['allowed_display']}. {fx}".strip())
        base = f.get("base_rule", f["rule_id"])
        title_ur = UR_TITLES.get(base, f["title"])
        room = f["title"].split(":", 1)[1].strip() if ":" in f["title"] else ""
        meas = "نقشے پر درج نہیں" if f["measured_display"] == "not found" else f"\u2066{f['measured_display']}\u2069"
        allow = f"\u2066{f['allowed_display']}\u2069"
        room_txt = f" (\u2066{room}\u2069)" if room else ""
        ur_lines.append(f"{title_ur}{room_txt}: ناپا گیا {meas}، اجازت {allow}۔")
    return {
        "en": {"summary": EN_VERDICT[v].format(n=n), "points": en_lines},
        "ur": {"summary": UR_VERDICT[v].format(n=n), "points": ur_lines},
        "engine": "template",
    }


def explain(verdict: dict, findings: list[dict], fixes: dict, plot: dict) -> dict:
    base = _template(verdict, findings, fixes)
    payload = {
        "verdict": verdict["verdict"],
        "plot": plot,
        "issues": [
            {
                "rule": f["title"],
                "clause": f["clause"],
                "status": f["status"],
                "measured": f["measured_display"],
                "allowed": f["allowed_display"],
                "fix": fixes.get(f["rule_id"], {}).get("text"),
            }
            for f in findings
            if f["status"] != "PASS"
        ],
    }
    system = (
        "You explain building-plan pre-scrutiny results for Pakistani homeowners and architects. "
        "You must NOT change the verdict, invent rules, numbers or clauses. Use only the JSON given. "
        "Remind that final approval is by the authority's officer. "
        'Reply as JSON: {"en": {"summary": str, "points": [str]}, "ur": {"summary": str, "points": [str]}} '
        "with Urdu in Urdu script, short sentences, one point per issue."
    )
    try:
        text, meta = llm.complete(system, json.dumps(payload, ensure_ascii=False))
        out = llm.extract_json(text)
        assert "en" in out and "ur" in out
        out["engine"] = f"{meta['provider']}:{meta['model']}"
        return out
    except Exception:  # noqa: BLE001
        return base


STOP = set("the a an of is what how much my for to in and be should does do i rule required minimum maximum".split())
UR_HINTS = {
    "پیچھے": "rear", "پچھلی": "rear", "سامنے": "front", "کوریج": "coverage", "اونچائی": "height",
    "منزل": "storeys", "کھڑکی": "window", "کچن": "kitchen", "کمرہ": "room", "کمرے": "room", "چوڑائی": "width",
}
ALIASES = {
    "back": "rear", "kitna": "", "jagah": "space", "setback": "space", "covered": "coverage", "floors": "storeys",
    "storey": "storeys", "tall": "height", "far": "far", "ventilation": "window",
}


def _tokens(q: str) -> set[str]:
    for k, v in UR_HINTS.items():
        if k in q:
            q += " " + v
    words = re.findall(r"[a-z]+", q.lower())
    out = set()
    for w in words:
        w = ALIASES.get(w, w)
        if w and w not in STOP:
            out.add(w)
    return out


def answer(question: str, lang: str, pack: dict, findings: list[dict], band: dict | None) -> dict:
    """Retrieve the most relevant rules + findings, then answer with citations."""
    q = _tokens(question)
    scored = []
    for r in pack["rules"]:
        text = " ".join([r["id"], r["title"], r["metric"], r.get("rationale", ""), " ".join(r.get("applies_to", []))]).lower()
        s = sum(1 for t in q if t in text)
        if s:
            scored.append((s, r))
    scored.sort(key=lambda x: -x[0])
    hits = [r for _, r in scored[:3]]
    rel = [f for f in findings if f.get("base_rule", f["rule_id"]) in {h["id"] for h in hits}]
    cites = [{"rule_id": h["id"], "clause": h["clause"], "title": h["title"]} for h in hits]

    if not hits:
        msg = (
            "I could not find a rule in this rule pack about that. I only answer from the loaded regulations."
            if lang != "ur"
            else "اس رول پیک میں اس بارے میں کوئی قاعدہ نہیں ملا۔ میں صرف لوڈ شدہ قواعد سے جواب دیتا ہوں۔"
        )
        return {"answer": msg, "citations": [], "engine": "retrieval"}

    def limit_text(r):
        if band and band["id"] in r["limits"]:
            from ..rules.engine import _fmt_rule

            return ("≤ " if r["op"] == "<=" else "≥ ") + _fmt_rule(r, r["limits"][band["id"]])
        return "not applicable to this plot size"

    facts = []
    for h in hits:
        mine = [f for f in rel if f.get("base_rule", f["rule_id"]) == h["id"]]
        facts.append(
            {
                "rule": h["title"],
                "clause": h["clause"],
                "limit_for_this_plot": limit_text(h),
                "band": band["label"] if band else None,
                "your_plan": [{"item": f["title"], "measured": f["measured_display"], "status": f["status"]} for f in mine],
            }
        )

    system = (
        "Answer the user's question about building regulations using ONLY the facts JSON. "
        "Cite clauses in square brackets. Do not invent numbers. If the facts do not answer it, say so. "
        f"Answer in {'Urdu (Urdu script)' if lang == 'ur' else 'English'}, in 2-4 sentences."
    )
    try:
        text, meta = llm.complete(system, json.dumps({"question": question, "facts": facts}, ensure_ascii=False), max_tokens=400)
        return {"answer": text.strip(), "citations": cites, "engine": f"{meta['provider']}:{meta['model']}"}
    except Exception:  # noqa: BLE001
        lines = []
        for fct in facts:
            st = "; ".join(f"{p['item']}: {p['measured']} ({p['status']})" for p in fct["your_plan"]) or "not measured in this plan"
            if lang == "ur":
                lines.append(f"{fct['rule']} [{fct['clause']}]: اس پلاٹ کے لیے حد {fct['limit_for_this_plot']}۔ آپ کا نقشہ: {st}۔")
            else:
                lines.append(f"{fct['rule']} [{fct['clause']}]: the limit for this plot is {fct['limit_for_this_plot']}. Your plan: {st}.")
        return {"answer": "\n".join(lines), "citations": cites, "engine": "retrieval"}


# ---------------------------------------------------------------- officer brief + objection letter
def _issue_lines(d: dict) -> list[dict]:
    fixes = d.get("fixes") or {}
    return [
        {"rule": f["title"], "clause": f["clause"], "status": f["status"], "measured": f.get("measured_display"),
         "allowed": f.get("allowed_display"), "fix": (fixes.get(f["rule_id"]) or {}).get("text"), "base": f.get("base_rule", f["rule_id"])}
        for f in d.get("findings", []) if f["status"] != "PASS"
    ]


def brief_template(sub: dict, d: dict) -> str:
    vd = d.get("verdict_detail") or {}
    m = d.get("measurements") or {}
    v = (sub.get("verdict") or "").replace("_", " ").lower()
    parts = [f"Automated pre-scrutiny: {v}."]
    if m:
        parts.append(f"Plot {m.get('plot_marla')} marla ({(d.get('band') or {}).get('label', 'band unknown')}), coverage {m.get('coverage_ratio', 0) * 100:.1f}%, FAR {m.get('far', 0):.2f}.")
    parts.append(f"{vd.get('fail_count', 0)} rule(s) fail and {vd.get('review_count', 0)} need your judgement.")
    issues = _issue_lines(d)
    if issues:
        parts.append("Check first: " + "; ".join(f"{i['rule']} ({i['measured']} vs {i['allowed']})" for i in issues[:3]) + ".")
    if d.get("fix_validation"):
        parts.append(f"A corrected layout passes the engine ({d['fix_validation']['verdict_after'].replace('_', ' ').lower()}).")
    if (d.get("site_check") or {}).get("status") == "NONE":
        parts.append("No site pin: confirm the site on the satellite view.")
    rec = {"COMPLIANT": "Recommended: confirm documents and approve.",
           "NON_COMPLIANT": "Recommended: return with the objection letter unless you have written reasons to override.",
           "NEEDS_OFFICER_REVIEW": "Recommended: check each flagged item on the drawing before deciding."}.get(sub.get("verdict") or "", "")
    parts.append(rec)
    return " ".join(p for p in parts if p)


def letter_template(sub: dict, d: dict) -> dict:
    issues = [i for i in _issue_lines(d) if i["status"] == "FAIL"]
    en = [f"Subject: Objections to building plan, application {sub['id']}", "",
          f"Dear {sub.get('applicant') or 'Applicant'},", "",
          f"The building plan submitted to {sub['authority']} for plot {sub.get('plot_no') or '—'}{', ' + sub['scheme'] if sub.get('scheme') else ''} "
          "was examined against the building and zoning regulations. It does not comply on the following points:", ""]
    ur = [f"موضوع: درخواست \u2066{sub['id']}\u2069 کے نقشے پر اعتراضات", "",
          f"محترم \u2066{sub.get('applicant') or 'درخواست گزار'}\u2069،", "",
          f"آپ کا جمع کرایا گیا نقشہ \u2066{sub['authority']}\u2069 کے تعمیراتی قواعد کے مطابق جانچا گیا۔ درج ذیل نکات پر نقشہ قواعد کے مطابق نہیں:", ""]
    for n, i in enumerate(issues, 1):
        en.append(f"{n}. {i['rule']} ({i['clause']}): measured {i['measured']}, allowed {i['allowed']}." + (f" Required change: {i['fix']}" if i.get("fix") else ""))
        title_ur = UR_TITLES.get(i["base"], i["rule"])
        ur.append(f"{n}۔ {title_ur}: ناپا گیا \u2066{i['measured']}\u2069، اجازت \u2066{i['allowed']}\u2069۔")
    en += ["", "Please revise the drawings accordingly and resubmit. This letter is based on automated pre-scrutiny and is issued subject to the authority officer's decision.", "", f"{sub['authority']} Building Control"]
    ur += ["", "براہِ کرم نقشے میں یہ تبدیلیاں کر کے دوبارہ جمع کروائیں۔ یہ خط خودکار پری اسکروٹنی پر مبنی ہے اور متعلقہ افسر کے فیصلے سے مشروط ہے۔", "", f"\u2066{sub['authority']}\u2069 بلڈنگ کنٹرول"]
    return {"en": "\n".join(en), "ur": "\n".join(ur)}


def officer_brief(sub: dict, d: dict) -> tuple[str, str]:
    system = ("Write a 3-4 sentence brief for the building-control officer who must decide this application. "
              "Use ONLY the facts given. State the pre-scrutiny result, the most important issues with numbers, and a recommended next action. "
              "Never say the plan is approved; the officer decides.")
    facts = {"result": sub.get("verdict"), "plot": d.get("measurements", {}).get("plot_marla"), "band": (d.get("band") or {}).get("label"),
             "issues": _issue_lines(d), "site": (d.get("site_check") or {}).get("detail"), "fix_available": bool(d.get("fix_validation"))}
    try:
        text, meta = llm.complete(system, json.dumps(facts, ensure_ascii=False), max_tokens=350)
        return text.strip(), f"{meta['provider']}:{meta['model']}"
    except Exception:  # noqa: BLE001
        return brief_template(sub, d), "template"


def objection_letter(sub: dict, d: dict) -> tuple[dict, str]:
    system = ("Draft a formal objection letter from a Pakistani development authority's building control to the applicant, "
              "listing each failing rule with clause, measured and allowed values and the required change. Use ONLY the facts. "
              "State that it is based on automated pre-scrutiny and subject to the officer's decision. "
              'Reply as JSON: {"en": "letter in English", "ur": "the same letter in Urdu script"}')
    facts = {"application": sub["id"], "applicant": sub.get("applicant"), "authority": sub["authority"], "plot_no": sub.get("plot_no"),
             "scheme": sub.get("scheme"), "failing": [i for i in _issue_lines(d) if i["status"] == "FAIL"]}
    try:
        text, meta = llm.complete(system, json.dumps(facts, ensure_ascii=False), max_tokens=1600)
        out = llm.extract_json(text)
        assert out.get("en") and out.get("ur")
        return {"en": out["en"], "ur": out["ur"]}, f"{meta['provider']}:{meta['model']}"
    except Exception:  # noqa: BLE001
        return letter_template(sub, d), "template"
