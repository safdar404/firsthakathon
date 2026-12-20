"""Remediation: compute the smallest geometric change that fixes setback/coverage/FAR
failures, produce a corrected PlanGraph, and write plain fix instructions for the rest.
The corrected plan is always re-checked by the same engine before it is offered."""
from __future__ import annotations

import copy
import math

from shapely.geometry import LineString, MultiPolygon, Point, Polygon
from shapely.affinity import translate

from ..geometry.measure import measure
from ..geometry.plan import PlanGraph
from .engine import _fmt, setback_strip

GEOMETRIC = {"LDA-FRONT-01": "front", "LDA-REAR-01": "rear", "LDA-SIDE-01": "side"}


def _largest(geom) -> Polygon | None:
    if geom.is_empty:
        return None
    if isinstance(geom, Polygon):
        return geom
    polys = [g for g in getattr(geom, "geoms", []) if isinstance(g, Polygon)]
    return max(polys, key=lambda p: p.area) if polys else None


def _inward_normal(plot: Polygon, edge: list[list[float]]) -> tuple[float, float]:
    (x1, y1), (x2, y2) = edge[0], edge[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1
    nx, ny = -dy / L, dx / L
    mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
    test = Point(mid.x + nx, mid.y + ny)
    if not plot.contains(test):
        nx, ny = -nx, -ny
    return nx, ny


def cut_edge(plan: PlanGraph, edge: list[list[float]], new_setback: float) -> PlanGraph:
    """Pull every floor back so it sits at least `new_setback` ft from `edge`."""
    p = copy.deepcopy(plan)
    plot = Polygon(p.plot)
    strip = setback_strip(plot, edge, new_setback)
    gf_old = Polygon(p.floors[0].polygon) if p.floors else None
    old_sb = gf_old.distance(LineString(edge)) if gf_old is not None else 0
    delta = max(0.0, new_setback - old_sb)
    nx, ny = _inward_normal(plot, edge)

    for f in p.floors:
        g = _largest(Polygon(f.polygon).difference(strip))
        if g is not None:
            f.polygon = [[round(x, 4), round(y, 4)] for x, y in g.exterior.coords]

    # windows that sat on the moved wall move with it
    new_windows = []
    edge_ls = LineString(edge)
    ex, ey = edge[-1][0] - edge[0][0], edge[-1][1] - edge[0][1]
    for w in p.windows:
        ls = LineString(w)
        wx, wy = w[-1][0] - w[0][0], w[-1][1] - w[0][1]
        cross = abs(ex * wy - ey * wx) / ((math.hypot(ex, ey) * math.hypot(wx, wy)) or 1)
        if delta > 0 and cross < 0.17 and edge_ls.distance(ls) <= old_sb + 0.6:
            ls = translate(ls, nx * delta, ny * delta)
        new_windows.append([[round(x, 4), round(y, 4)] for x, y in ls.coords])
    p.windows = new_windows

    floors_by_level = {f.level: Polygon(f.polygon) for f in p.floors}
    kept = []
    for r in p.rooms:
        fl = floors_by_level.get(r.level)
        g = _largest(Polygon(r.polygon).intersection(fl)) if fl is not None else None
        if g is None or g.area < 1:
            p.warnings.append(f"Room {r.name} removed by the fix (no area left).")
            continue
        r.polygon = [[round(x, 4), round(y, 4)] for x, y in g.exterior.coords]
        rp = Polygon(r.polygon)
        r.windows = sum(1 for w in p.windows if rp.exterior.distance(LineString(w)) < 0.6)
        kept.append(r)
    p.rooms = kept
    return p


def remediate(plan: PlanGraph, m: dict, pack: dict, band: dict, findings: list[dict], marla: float) -> dict:
    bid = band["id"]
    rules = {r["id"]: r for r in pack["rules"]}
    fixed = copy.deepcopy(plan)
    changes: list[dict] = []
    failing = {f.get("base_rule", f["rule_id"]) for f in findings if f["status"] == "FAIL"}

    # 1) setbacks
    for rid, side in GEOMETRIC.items():
        if rid not in failing:
            continue
        r = rules[rid]
        # clear the limit AND the measurement tolerance, rounded up to the next whole inch
        req = (math.ceil((r["limits"][bid] + r.get("tolerance", 0)) * 12) + 1) / 12
        mm = measure(fixed, pack["marla_sqft"])
        edges = [mm["front_edge"]] if side == "front" else [mm["rear_edge"]] if side == "rear" else mm["side_edges"]
        for e in edges:
            before = Polygon(fixed.floors[0].polygon).distance(LineString(e))
            if before < req:
                fixed = cut_edge(fixed, e, req)
                changes.append({"rule": rid, "edge": side, "from_ft": round(before, 3), "to_ft": round(req, 3)})

    # 2) coverage / FAR: pull the rear wall further in, smallest depth that passes
    cov_lim = rules.get("LDA-COV-01", {}).get("limits", {}).get(bid)
    far_lim = rules.get("LDA-FAR-01", {}).get("limits", {}).get(bid)
    mm = measure(fixed, pack["marla_sqft"])

    def ok(mx):
        c = cov_lim is None or mx["coverage_ratio"] <= cov_lim - 0.003
        f = far_lim is None or mx["far"] <= far_lim - 0.006
        return c and f

    if not ok(mm):
        rear = mm["rear_edge"]
        lo = mm["rear_setback"]
        gf = Polygon(fixed.floors[0].polygon)
        far_pt = max(LineString(rear).distance(Point(c)) for c in gf.exterior.coords)
        hi = far_pt - 1.0
        best = None
        for _ in range(40):
            mid = (lo + hi) / 2
            trial = cut_edge(fixed, rear, mid)
            if ok(measure(trial, pack["marla_sqft"])):
                best, hi = (mid, trial), mid
            else:
                lo = mid
        if best:
            start = mm["rear_setback"]
            # round the new wall position up to the next inch so drawings stay clean
            target = math.ceil(best[0] * 12) / 12
            fixed = cut_edge(fixed, rear, target)
            changes.append({"rule": "LDA-COV-01/FAR-01", "edge": "rear", "from_ft": round(start, 3), "to_ft": round(target, 3)})

    m_fixed = measure(fixed, pack["marla_sqft"])
    fixes: dict[str, dict] = {}
    for f in findings:
        rid = f.get("base_rule", f["rule_id"])
        if f["status"] == "PASS":
            continue
        if f["status"] == "UNSURE":
            text = f.get("note") or (
                f"An officer should verify this item ({f['title']}); the automated measurement is not conclusive."
            )
            fixes[f["rule_id"]] = {"type": "review", "text": text}
            continue
        if rid in GEOMETRIC or rid in ("LDA-COV-01", "LDA-FAR-01"):
            parts = []
            for side in ("front", "rear", "side"):
                if not any(c["edge"] == side for c in changes):
                    continue
                key = f"{side}_setback"
                a, b = m.get(key), m_fixed.get(key)
                if a is None or b is None:
                    continue
                parts.append(
                    f"move the {side} wall in by {_fmt(b - a, 'ft')}, so the {side} open space goes from {_fmt(a, 'ft')} to {_fmt(b, 'ft')}"
                )
            moves = "; ".join(parts)
            gf_delta = (m["gf_area_sqft"] or 0) - (m_fixed["gf_area_sqft"] or 0)
            fixes[f["rule_id"]] = {
                "type": "geometric",
                "text": (moves[0].upper() + moves[1:] if moves else "Reduce the built footprint.")
                + (f". Ground floor shrinks by {gf_delta:,.0f} sq ft." if gf_delta > 1 else ""),
            }
        elif rid in ("LDA-ROOM-WIDTH-01",):
            need = f["allowed"] - f["measured"]
            fixes[f["rule_id"]] = {"type": "design", "text": f"Widen this room by at least {_fmt(need, 'ft')} (to {_fmt(f['allowed'], 'ft')} or more), or reclassify it as a store or dressing room."}
        elif rid in ("LDA-ROOM-AREA-01", "LDA-KITCHEN-01"):
            need = f["allowed"] - f["measured"]
            fixes[f["rule_id"]] = {"type": "design", "text": f"Increase the floor area by at least {need:,.0f} sq ft (to {f['allowed']:,.0f} sq ft)."}
        elif rid == "LDA-VENT-01":
            fixes[f["rule_id"]] = {"type": "design", "text": "Add at least one window on an external wall or facing an open space."}
        elif rid == "LDA-HT-01":
            fixes[f["rule_id"]] = {"type": "design", "text": f"Lower the parapet so the height from road crown is {_fmt(f['allowed'], 'ft')} or less."}
        elif rid == "LDA-STOREY-01":
            fixes[f["rule_id"]] = {"type": "design", "text": f"Remove a floor; at most {int(f['allowed'])} storeys are allowed for this plot size."}
        else:
            fixes[f["rule_id"]] = {"type": "design", "text": "Revise the design to meet this rule."}

    return {"fixes": fixes, "changes": changes, "fixed_plan": fixed if changes else None}
