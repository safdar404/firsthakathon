"""Deterministic compliance engine.

Same plan + same rule-pack version => same findings and same verdict, every time.
No LLM is called here. Each finding carries the clause, measured vs allowed value,
confidence and the geometry to highlight on the drawing.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml
from shapely.geometry import LineString, Polygon, mapping

from ..geometry.plan import PlanGraph

ENGINE_VERSION = "1.0.0"
CONFIDENCE_MIN = 0.85
PACK_DIR = Path(__file__).parent / "packs"

COMPLIANT = "COMPLIANT"
NON_COMPLIANT = "NON_COMPLIANT"
NEEDS_REVIEW = "NEEDS_OFFICER_REVIEW"


def load_builtin_packs() -> list[dict]:
    return [yaml.safe_load(p.read_text()) for p in sorted(PACK_DIR.glob("*.yaml"))]


def band_for(pack: dict, marla: float) -> Optional[dict]:
    for b in pack["bands"]:
        if b["min_marla"] <= marla < b["max_marla"]:
            return b
    return None


def _poly_coords(geom) -> list[list[list[float]]]:
    """Shapely geometry -> list of polygons (each a list of [x, y])."""
    if geom is None or geom.is_empty:
        return []
    gj = mapping(geom)
    out = []
    if gj["type"] == "Polygon":
        out.append([list(c) for c in gj["coordinates"][0]])
    elif gj["type"] in ("MultiPolygon", "GeometryCollection"):
        for g in getattr(geom, "geoms", []):
            out.extend(_poly_coords(g))
    return out


def setback_strip(plot: Polygon, edge: list[list[float]], width: float) -> Polygon:
    return plot.intersection(LineString(edge).buffer(width, cap_style=2, join_style=2))


def _fmt(v: Any, unit: str) -> str:
    if v is None:
        return "not found"
    if unit == "ratio":
        return f"{v * 100:.1f}%"
    if unit == "ft":
        ft = int(v)
        inch = round((v - ft) * 12)
        if inch == 12:
            ft, inch = ft + 1, 0
        return f"{ft} ft {inch} in"
    if unit == "sqft":
        return f"{v:,.0f} sq ft"
    if unit == "count":
        return f"{int(v)}"
    return str(v)


def _fmt_rule(rule: dict, v: Any) -> str:
    if rule["metric"] == "far" and v is not None:
        return f"1 : {v:.2f}"
    if rule["metric"] == "size_mismatch_ratio" and v is not None:
        return f"{v * 100:.1f}% difference"
    return _fmt(v, rule["unit"])


def _status(value, limit, op, tol, confidence) -> str:
    if value is None:
        return "UNSURE"
    if confidence < CONFIDENCE_MIN:
        return "UNSURE"
    if tol and abs(value - limit) <= tol and value != limit:
        return "UNSURE"  # borderline: inside measurement tolerance
    ok = value <= limit if op == "<=" else value >= limit
    return "PASS" if ok else "FAIL"


def evaluate(plan: PlanGraph, m: dict, pack: dict, marla_override: Optional[float] = None) -> dict:
    plot = Polygon(plan.plot)
    gf = plan.floor(0)
    gf_poly = Polygon(gf.polygon) if gf else None
    marla = marla_override if marla_override is not None else m["plot_marla"]
    band = band_for(pack, marla)
    conf = plan.extraction_confidence
    findings: list[dict] = []

    if band is None:
        return {
            "band": None,
            "findings": [
                {
                    "rule_id": "SCOPE-01",
                    "title": "Plot size outside this rule pack",
                    "clause": pack["title"],
                    "status": "UNSURE",
                    "severity": "review",
                    "measured": m["plot_marla"],
                    "measured_display": f'{m["plot_marla"]:.2f} marla',
                    "allowed_display": "covered size bands only",
                    "confidence": conf,
                    "highlight": _poly_coords(plot),
                    "message": "The plot size is outside the bands this rule pack covers. An officer must review it.",
                    "verified": True,
                }
            ],
        }

    bid = band["id"]
    for rule in pack["rules"]:
        limit = rule["limits"].get(bid)
        if limit is None:
            continue  # rule not applicable to this size band
        verified = bool(rule.get("verified")) or bid in rule.get("verified_bands", [])
        base = {
            "rule_id": rule["id"],
            "title": rule["title"],
            "clause": rule["clause"],
            "severity": rule.get("severity", "mandatory"),
            "unit": rule["unit"],
            "op": rule["op"],
            "allowed": limit,
            "allowed_display": ("≤ " if rule["op"] == "<=" else "≥ ") + _fmt_rule(rule, limit),
            "verified": verified,
            "source_url": rule.get("source_url"),
            "rationale": rule.get("rationale", ""),
        }
        metric = rule["metric"]

        if metric.startswith("room_"):
            targets = [r for r in m["rooms"] if r["type"] in rule.get("applies_to", [])]
            key = {"room_area": "area", "room_min_width": "min_width", "room_windows": "windows"}[metric]
            for r in targets:
                v = r[key]
                st = _status(v, limit, rule["op"], rule.get("tolerance", 0), conf)
                room_poly = next(Polygon(x.polygon) for x in plan.rooms if x.id == r["id"])
                findings.append(
                    {
                        **base,
                        "rule_id": f'{rule["id"]}:{r["id"]}',
                        "base_rule": rule["id"],
                        "title": f'{rule["title"]}: {r["name"]}',
                        "room_id": r["id"],
                        "level": r["level"],
                        "measured": v,
                        "measured_display": _fmt_rule(rule, v),
                        "status": st,
                        "confidence": conf,
                        "highlight": _poly_coords(room_poly) if st != "PASS" else [],
                    }
                )
            continue

        v = m.get(metric)
        st = _status(v, limit, rule["op"], rule.get("tolerance", 0), conf)
        if rule.get("severity") == "review" and st == "FAIL":
            st = "UNSURE"  # review-only rules never reject on their own
        hl = []
        if st != "PASS" and gf_poly is not None:
            if metric in ("front_setback", "rear_setback"):
                edge = m["front_edge"] if metric == "front_setback" else m["rear_edge"]
                hl = _poly_coords(setback_strip(plot, edge, limit).intersection(gf_poly))
            elif metric == "side_setback":
                geoms = [setback_strip(plot, e, limit).intersection(gf_poly) for e in m["side_edges"]]
                for g in geoms:
                    hl.extend(_poly_coords(g))
            elif metric in ("coverage_ratio", "far", "height_ft", "storeys"):
                hl = _poly_coords(gf_poly)
            elif metric == "size_mismatch_ratio":
                hl = _poly_coords(plot)
        note = None
        if v is None and metric == "height_ft":
            note = "Height is not annotated on the drawing (add META text HEIGHT=<feet>)."
        if v is None and metric == "size_mismatch_ratio":
            continue  # no declared size given: nothing to compare
        findings.append(
            {
                **base,
                "base_rule": rule["id"],
                "measured": v,
                "measured_display": _fmt_rule(rule, v),
                "status": st,
                "confidence": conf,
                "highlight": hl,
                "note": note,
            }
        )
    return {"band": band, "findings": findings}


def verdict(findings: list[dict]) -> dict:
    fails = [f for f in findings if f["status"] == "FAIL" and f.get("severity") == "mandatory"]
    unsure = [f for f in findings if f["status"] == "UNSURE"]
    if fails:
        v = NON_COMPLIANT
    elif unsure:
        v = NEEDS_REVIEW
    else:
        v = COMPLIANT
    return {
        "verdict": v,
        "fail_count": len(fails),
        "review_count": len(unsure),
        "pass_count": sum(1 for f in findings if f["status"] == "PASS"),
        "total": len(findings),
        "unverified_rules_used": sorted({f.get("base_rule", f["rule_id"]) for f in findings if not f.get("verified")}),
    }
