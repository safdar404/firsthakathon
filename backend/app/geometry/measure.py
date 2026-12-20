"""Deterministic measurements on a PlanGraph. No AI here: pure geometry (Shapely)."""
from __future__ import annotations

import math
from typing import Optional

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

from .plan import PlanGraph


def _edges(poly: Polygon) -> list[LineString]:
    c = list(poly.exterior.coords)
    return [LineString([c[i], c[i + 1]]) for i in range(len(c) - 1) if c[i] != c[i + 1]]


def classify_edges(plan: PlanGraph) -> dict:
    plot = Polygon(plan.plot)
    edges = _edges(plot)
    if plan.road and len(plan.road) >= 2:
        road = LineString(plan.road)
        dist = [road.distance(e.centroid) for e in edges]
    else:  # fallback: lowest edge is the front
        dist = [e.centroid.y for e in edges]
    front_i = min(range(len(edges)), key=lambda i: dist[i])
    rear_i = max(range(len(edges)), key=lambda i: dist[i])
    sides = [i for i in range(len(edges)) if i not in (front_i, rear_i)]
    return {"edges": edges, "front": front_i, "rear": rear_i, "sides": sides}


def min_width(poly: Polygon) -> float:
    rect = poly.minimum_rotated_rectangle
    c = list(rect.exterior.coords)
    a = math.dist(c[0], c[1])
    b = math.dist(c[1], c[2])
    return min(a, b)


def measure(plan: PlanGraph, marla_sqft: float = 225.0, declared_marla: Optional[float] = None) -> dict:
    plot = Polygon(plan.plot)
    ec = classify_edges(plan)
    edges = ec["edges"]
    gf = plan.floor(0)
    gf_poly = Polygon(gf.polygon) if gf else None
    floor_polys = [Polygon(f.polygon) for f in plan.floors]
    covered_total = sum(p.area for p in floor_polys)

    def setback(i):
        return round(gf_poly.distance(edges[i]), 3) if gf_poly is not None else None

    side_vals = [setback(i) for i in ec["sides"]]
    storeys_meta = plan.meta.get("STOREYS")
    height_meta = plan.meta.get("HEIGHT")

    def num(v):
        try:
            return float(str(v).replace("FT", "").replace("'", "").strip())
        except (TypeError, ValueError):
            return None

    rooms = []
    for r in plan.rooms:
        p = Polygon(r.polygon)
        rooms.append(
            {
                "id": r.id,
                "name": r.name,
                "type": r.type,
                "level": r.level,
                "habitable": r.habitable,
                "area": round(p.area, 2),
                "min_width": round(min_width(p), 3),
                "windows": r.windows,
            }
        )

    plot_marla = plot.area / marla_sqft
    m = {
        "marla_sqft": marla_sqft,
        "plot_area_sqft": round(plot.area, 2),
        "plot_marla": round(plot_marla, 2),
        "declared_marla": declared_marla,
        "size_mismatch_ratio": (
            round(abs(plot_marla - declared_marla) / declared_marla, 4) if declared_marla else None
        ),
        "gf_area_sqft": round(gf_poly.area, 2) if gf_poly is not None else None,
        "covered_area_sqft": round(covered_total, 2),
        "coverage_ratio": round(gf_poly.area / plot.area, 4) if gf_poly is not None else None,
        "far": round(covered_total / plot.area, 4),
        "front_setback": setback(ec["front"]),
        "rear_setback": setback(ec["rear"]),
        "side_setback": min(side_vals) if side_vals else None,
        "storeys": int(num(storeys_meta)) if num(storeys_meta) else len(plan.floors),
        "storeys_source": "annotation" if storeys_meta else "floor count",
        "height_ft": num(height_meta),
        "front_edge": [list(c) for c in edges[ec["front"]].coords],
        "rear_edge": [list(c) for c in edges[ec["rear"]].coords],
        "side_edges": [[list(c) for c in edges[i].coords] for i in ec["sides"]],
        "rooms": rooms,
        "footprint_union_area": round(unary_union(floor_polys).area, 2) if floor_polys else 0,
    }
    return m
