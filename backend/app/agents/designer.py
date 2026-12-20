"""Design-Fix Agent: the LLM proposes room-level design changes (move a wall, enlarge a room,
add a window, reclassify a room); the deterministic engine re-checks every proposal and only
proposals that fix something and break nothing are offered.
"""
from __future__ import annotations

import copy
import json

from shapely.geometry import LineString, Polygon

from ..geometry.measure import measure
from ..geometry.plan import PlanGraph, classify_room
from ..rules.engine import evaluate, verdict
from . import llm

ROOM_RULES = {"LDA-ROOM-AREA-01", "LDA-ROOM-WIDTH-01", "LDA-KITCHEN-01", "LDA-VENT-01"}

SYSTEM = (
    "You are an architect fixing room-level problems in a Pakistani house plan so it meets the building rules. "
    "Coordinates are in feet. Propose at most 2 alternative design changes. Each change may only use these operations:\n"
    '  {"op": "set_room_polygon", "room_id": "R6", "polygon": [[x,y], ...]}  // reshape a room (e.g. move a shared wall)\n'
    '  {"op": "add_window", "room_id": "R3", "segment": [[x,y],[x,y]]}     // window on an EXTERNAL wall of the footprint\n'
    '  {"op": "rename_room", "room_id": "R5", "name": "Store"}             // reclassify a room\n'
    "Rules: rooms must stay inside the ground-floor footprint and must not overlap. When you enlarge one room, shrink its "
    "neighbour by the same wall move. Keep every other room meeting its minimums. Do not change the footprint. "
    'Reply ONLY as JSON: {"options": [{"title": str, "rationale": str, "ops": [...]}]}'
)


def _failing_room_findings(findings):
    return [f for f in findings if f["status"] == "FAIL" and f.get("base_rule") in ROOM_RULES]


def apply_ops(plan: PlanGraph, ops: list[dict]) -> tuple[PlanGraph, list[str]]:
    p = copy.deepcopy(plan)
    errors: list[str] = []
    rooms = {r.id: r for r in p.rooms}
    for op in ops:
        kind = op.get("op")
        room = rooms.get(str(op.get("room_id")))
        if room is None:
            errors.append(f"Unknown room {op.get('room_id')}")
            continue
        if kind == "set_room_polygon":
            poly = [[float(x), float(y)] for x, y in op["polygon"]]
            if len(poly) < 3 or not Polygon(poly).is_valid:
                errors.append(f"Invalid polygon for {room.name}")
                continue
            room.polygon = poly
        elif kind == "add_window":
            p.windows.append([[float(x), float(y)] for x, y in op["segment"]])
        elif kind == "rename_room":
            room.name = str(op["name"])[:40]
            room.type = classify_room(room.name)
        else:
            errors.append(f"Operation {kind} is not allowed")

    floors = {f.level: Polygon(f.polygon) for f in p.floors}
    for r in p.rooms:
        fl = floors.get(r.level)
        rp = Polygon(r.polygon)
        if fl is not None and rp.difference(fl).area > 0.5:
            errors.append(f"{r.name} extends outside the building footprint")
    same = {}
    for r in p.rooms:
        same.setdefault(r.level, []).append(r)
    for lvl, rs in same.items():
        for i in range(len(rs)):
            for j in range(i + 1, len(rs)):
                if Polygon(rs[i].polygon).intersection(Polygon(rs[j].polygon)).area > 0.5:
                    errors.append(f"{rs[i].name} overlaps {rs[j].name}")
    gf = floors.get(0)
    for op in ops:
        if op.get("op") == "add_window" and gf is not None:
            if gf.exterior.distance(LineString(op["segment"])) > 0.6:
                errors.append("A new window is not on an external wall")
    # recount windows
    wins = [LineString(w) for w in p.windows]
    for r in p.rooms:
        r.windows = sum(1 for w in wins if Polygon(r.polygon).exterior.distance(w) < 0.6)
    return p, errors


def validate_option(plan: PlanGraph, findings: list[dict], pack: dict, declared, option: dict) -> dict:
    new_plan, errors = apply_ops(plan, option.get("ops", []))
    res = {"title": str(option.get("title", "Design change"))[:120], "rationale": str(option.get("rationale", ""))[:600],
           "ops": option.get("ops", []), "errors": errors, "valid": False}
    if errors:
        return res
    m2 = measure(new_plan, pack["marla_sqft"], declared)
    e2 = evaluate(new_plan, m2, pack)
    before = {f["rule_id"]: f["status"] for f in findings}
    after = {f["rule_id"]: f["status"] for f in e2["findings"]}
    targeted = [f["rule_id"] for f in _failing_room_findings(findings)]
    fixed = [r for r in targeted if after.get(r) == "PASS"]
    new_fail = [r for r, s in after.items() if s == "FAIL" and before.get(r) == "PASS"]
    v2 = verdict(e2["findings"])
    res.update({
        "fixed": fixed,
        "still_failing": [r for r in targeted if after.get(r) != "PASS"],
        "new_failures": new_fail,
        "verdict_after": v2["verdict"],
        "valid": bool(fixed) and not new_fail,
        "plan": new_plan.model_dump(),
    })
    return res


def propose(plan: PlanGraph, m: dict, pack: dict, band: dict, findings: list[dict], declared) -> dict:
    failing = _failing_room_findings(findings)
    if not failing:
        return {"options": [], "engine": None}
    limits = {r["id"]: r["limits"].get(band["id"]) for r in pack["rules"] if r["id"] in ROOM_RULES}
    payload = {
        "ground_floor_footprint": next((f.polygon for f in plan.floors if f.level == 0), []),
        "rooms": [{"id": r.id, "name": r.name, "type": r.type, "level": r.level, "polygon": r.polygon, "windows": r.windows} for r in plan.rooms],
        "windows": plan.windows,
        "limits_for_this_plot": {"habitable_room_min_area_sqft": limits.get("LDA-ROOM-AREA-01"), "habitable_room_min_width_ft": limits.get("LDA-ROOM-WIDTH-01"),
                                  "kitchen_min_area_sqft": limits.get("LDA-KITCHEN-01"), "habitable_room_min_windows": limits.get("LDA-VENT-01")},
        "problems": [{"room_id": f.get("room_id"), "rule": f["title"], "measured": f["measured_display"], "allowed": f["allowed_display"]} for f in failing],
    }
    text, meta = llm.complete(SYSTEM, json.dumps(payload), max_tokens=2500, temperature=0.2)
    data = llm.extract_json(text)
    options = [validate_option(plan, findings, pack, declared, o) for o in (data.get("options") or [])[:2]]
    return {"options": options, "engine": f"{meta['provider']}:{meta['model']}"}
