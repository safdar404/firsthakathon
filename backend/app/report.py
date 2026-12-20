"""Pre-scrutiny report (PDF) and corrected-plan DXF export."""
from __future__ import annotations

import io

import ezdxf
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Polygon as RLPoly, String
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

VERDICT_LABEL = {
    "COMPLIANT": ("Compliant", colors.HexColor("#15803d")),
    "NON_COMPLIANT": ("Non-compliant", colors.HexColor("#b91c1c")),
    "NEEDS_OFFICER_REVIEW": ("Needs officer review", colors.HexColor("#b45309")),
}


def _plan_drawing(plan: dict, findings: list[dict], w=170 * mm, h=95 * mm) -> Drawing:
    pts = plan["plot"]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    s = min((w - 20) / (maxx - minx), (h - 20) / (maxy - miny))
    ox = (w - (maxx - minx) * s) / 2
    oy = (h - (maxy - miny) * s) / 2

    def tr(poly):
        out = []
        for x, y in poly:
            out += [ox + (x - minx) * s, oy + (y - miny) * s]
        return out

    dr = Drawing(w, h)
    dr.add(RLPoly(tr(pts), fillColor=colors.HexColor("#f1f5f9"), strokeColor=colors.HexColor("#334155"), strokeWidth=1))
    gf = next((f for f in plan["floors"] if f["level"] == 0), None)
    if gf:
        dr.add(RLPoly(tr(gf["polygon"]), fillColor=colors.HexColor("#dbeafe"), strokeColor=colors.HexColor("#1d4ed8"), strokeWidth=1))
    for r in plan["rooms"]:
        if r["level"] != 0:
            continue
        dr.add(RLPoly(tr(r["polygon"]), fillColor=None, strokeColor=colors.HexColor("#64748b"), strokeWidth=0.4))
        cx = sum(p[0] for p in r["polygon"]) / len(r["polygon"])
        cy = sum(p[1] for p in r["polygon"]) / len(r["polygon"])
        dr.add(String(ox + (cx - minx) * s, oy + (cy - miny) * s, r["name"], fontSize=5.5, textAnchor="middle", fillColor=colors.HexColor("#334155")))
    for f in findings:
        if f["status"] == "PASS":
            continue
        col = colors.Color(0.86, 0.15, 0.15, alpha=0.35) if f["status"] == "FAIL" else colors.Color(0.85, 0.55, 0.05, alpha=0.35)
        for poly in f.get("highlight", []):
            dr.add(RLPoly(tr(poly), fillColor=col, strokeColor=None))
    return dr


def build_pdf(sub: dict) -> bytes:
    d = sub["data"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Pre-scrutiny report {sub['id']}")
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, leading=10, textColor=colors.HexColor("#475569"))
    story = []
    label, col = VERDICT_LABEL.get(sub["verdict"] or "", ("Pending", colors.grey))
    story.append(Paragraph("<b>NaqshaCheck AI · Automated pre-scrutiny report</b>", ParagraphStyle("t", parent=ss["Title"], fontSize=15, alignment=0)))
    story.append(Paragraph(f"Application {sub['id']} (revision {sub['revision']}) · {sub['authority']} · {sub['scheme'] or '—'} · plot {sub['plot_no'] or '—'}", small))
    story.append(Spacer(1, 6))
    vt = Table([[Paragraph(f"<font color='white'><b>Pre-scrutiny result: {label}</b></font>", body)]], colWidths=[174 * mm])
    vt.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), col), ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 7)]))
    story.append(vt)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        "This is an automated pre-scrutiny produced by a deterministic rules engine. It is not a building-plan approval. "
        "Approval is a statutory act performed only by the authority's officer (see sign-off below).", small))
    story.append(Spacer(1, 8))

    if d.get("officer_brief"):
        story.append(Paragraph(f"<b>Officer brief</b> ({d['officer_brief'].get('engine', '')}): {d['officer_brief']['text']}", body))
        story.append(Spacer(1, 6))
    m = d.get("measurements") or {}
    if m:
        story.append(Paragraph(
            f"<b>Plot:</b> {m['plot_area_sqft']:,.0f} sq ft ({m['plot_marla']} marla; declared {sub['declared_marla'] or '—'}) · "
            f"<b>Size band:</b> {(d.get('band') or {}).get('label', '—')} · <b>Rule pack:</b> {d.get('pack_id')} v{d.get('pack_version')} · "
            f"<b>Engine:</b> {d.get('engine_version')}", body))
        story.append(Spacer(1, 6))
    if d.get("plan"):
        story.append(_plan_drawing(d["plan"], d["findings"]))
        story.append(Paragraph("Red = failing area, amber = needs review.", small))
        story.append(Spacer(1, 6))

    rows = [["Rule", "Clause", "Measured", "Allowed", "Result"]]
    for f in d.get("findings", []):
        rows.append([Paragraph(f["title"], small), Paragraph(f["clause"], small), f.get("measured_display", ""), f.get("allowed_display", ""),
                     {"PASS": "Pass", "FAIL": "Fail", "UNSURE": "Review"}[f["status"]]])
    t = Table(rows, colWidths=[52 * mm, 44 * mm, 28 * mm, 30 * mm, 20 * mm], repeatRows=1)
    style = [("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8), ("FONT", (0, 1), (-1, -1), "Helvetica", 7.5),
             ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cbd5e1")),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    for i, f in enumerate(d.get("findings", []), start=1):
        c = {"PASS": "#dcfce7", "FAIL": "#fee2e2", "UNSURE": "#fef3c7"}[f["status"]]
        style.append(("BACKGROUND", (4, i), (4, i), colors.HexColor(c)))
    t.setStyle(TableStyle(style))
    story.append(t)
    story.append(Spacer(1, 8))

    fixes = d.get("fixes") or {}
    if fixes:
        story.append(Paragraph("<b>Required changes / officer checks</b>", body))
        for rid, fx in fixes.items():
            story.append(Paragraph(f"• <b>{rid}</b>: {fx['text']}", body))
        story.append(Spacer(1, 6))
    unv = (d.get("verdict_detail") or {}).get("unverified_rules_used") or []
    if unv:
        story.append(Paragraph(
            f"<font color='#b45309'><b>Demo rule values:</b> {', '.join(unv)} use placeholder limits that must be verified against the gazetted regulations.</font>", small))
        story.append(Spacer(1, 6))

    letter = d.get("objection_letter")
    if letter and letter.get("en"):
        story.append(Paragraph("<b>Draft objection letter (English)</b>", body))
        for line in letter["en"].split("\n"):
            story.append(Paragraph(line.replace("&", "&amp;").replace("<", "&lt;") or "&nbsp;", small))
        story.append(Spacer(1, 6))
    dec = d.get("decision")
    story.append(Paragraph("<b>Officer sign-off</b>", body))
    if dec:
        story.append(Paragraph(
            f"Decision: <b>{dec['decision_label']}</b> by {dec['officer']} ({dec.get('designation') or 'Officer'}) on {dec['at']} · "
            f"certificate {dec['reference']}<br/>Remarks: {dec.get('remarks') or '—'}", body))
    else:
        story.append(Paragraph("Pending. Awaiting the authority officer's decision.", body))
    story.append(Spacer(1, 6))
    story.append(Paragraph(f"Drawing SHA-256: {sub['file_sha256']}", small))
    doc.build(story)
    return buf.getvalue()


def plan_to_dxf(plan: dict) -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 2
    msp = doc.modelspace()
    msp.add_lwpolyline(plan["plot"], close=True, dxfattribs={"layer": "PLOT"})
    if plan.get("road"):
        msp.add_lwpolyline(plan["road"], dxfattribs={"layer": "ROAD"})
    for f in plan["floors"]:
        msp.add_lwpolyline(f["polygon"], close=True, dxfattribs={"layer": f"FLOOR_{f['level']}"})
    for r in plan["rooms"]:
        msp.add_lwpolyline(r["polygon"], close=True, dxfattribs={"layer": f"ROOM_{r['level']}"})
        cx = sum(p[0] for p in r["polygon"]) / len(r["polygon"])
        cy = sum(p[1] for p in r["polygon"]) / len(r["polygon"])
        msp.add_text(r["name"], dxfattribs={"layer": f"ROOM_{r['level']}", "height": 0.8, "insert": (cx - 2, cy)})
    for w in plan["windows"]:
        msp.add_lwpolyline(w, dxfattribs={"layer": "WINDOW"})
    for i, (k, v) in enumerate(plan.get("meta", {}).items()):
        msp.add_text(f"{k}={v}", dxfattribs={"layer": "META", "height": 1, "insert": (0, -6 - 2 * i)})
    s = io.StringIO()
    doc.write(s)
    return s.getvalue().encode()
