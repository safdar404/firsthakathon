"""DXF -> PlanGraph.

Layer convention (documented in README, easy for draftsmen to follow):
  PLOT        closed polyline, plot boundary
  ROAD        line along the road side of the plot
  FLOOR_0     closed polyline, ground-floor footprint (FLOOR_1, FLOOR_2 ... upper floors)
  ROOM_0      closed polylines, one per room (ROOM_1 ... upper floors)
  TEXT inside a room polygon (any layer starting with ROOM) = room label
  WINDOW      lines on walls;  DOOR  lines on walls
  META        TEXT entities "KEY=VALUE", e.g. STOREYS=2, HEIGHT=30
"""
from __future__ import annotations

import io
import re

import ezdxf
from shapely.geometry import LineString, Point as SPoint, Polygon

from .plan import Floor, PlanGraph, Room, classify_room

# $INSUNITS -> factor to feet
UNIT_TO_FT = {1: 1 / 12, 2: 1.0, 4: 1 / 304.8, 5: 1 / 30.48, 6: 3.28084}


class DXFReadError(ValueError):
    pass


def _closed_points(e) -> list[list[float]] | None:
    t = e.dxftype()
    if t == "LWPOLYLINE":
        pts = [[p[0], p[1]] for p in e.get_points("xy")]
        if not e.closed and len(pts) > 2 and pts[0] != pts[-1]:
            # treat nearly-closed polylines as closed
            if SPoint(pts[0]).distance(SPoint(pts[-1])) > 1e-6:
                return None
        return pts
    if t == "POLYLINE":
        pts = [[v.dxf.location.x, v.dxf.location.y] for v in e.vertices]
        return pts if e.is_closed or (pts and pts[0] == pts[-1]) else None
    return None


def _line_points(e) -> list[list[float]] | None:
    t = e.dxftype()
    if t == "LINE":
        return [[e.dxf.start.x, e.dxf.start.y], [e.dxf.end.x, e.dxf.end.y]]
    if t == "LWPOLYLINE":
        return [[p[0], p[1]] for p in e.get_points("xy")]
    return None


def _text(e) -> tuple[str, float, float] | None:
    t = e.dxftype()
    if t == "TEXT":
        return e.dxf.text, e.dxf.insert.x, e.dxf.insert.y
    if t == "MTEXT":
        return e.plain_text(), e.dxf.insert.x, e.dxf.insert.y
    return None


def read_dxf(data: bytes) -> PlanGraph:
    try:
        doc = ezdxf.read(io.StringIO(data.decode("utf-8", errors="ignore")))
    except Exception as exc:  # noqa: BLE001
        raise DXFReadError(f"Could not read DXF: {exc}") from exc

    warnings: list[str] = []
    conf = 0.98
    ins = doc.header.get("$INSUNITS", 0)
    if ins in UNIT_TO_FT:
        k = UNIT_TO_FT[ins]
    else:
        k = 1.0
        conf = 0.9
        warnings.append("Drawing units not set ($INSUNITS); assumed feet.")

    def sc(pts):
        return [[round(x * k, 4), round(y * k, 4)] for x, y in pts]

    msp = doc.modelspace()
    plot = None
    road = None
    floors: dict[int, list] = {}
    room_polys: list[tuple[int, list]] = []
    texts: list[tuple[str, str, float, float]] = []
    windows, doors = [], []
    meta: dict[str, str] = {}

    for e in msp:
        layer = e.dxf.layer.upper()
        txt = _text(e)
        if txt:
            s, x, y = txt
            if layer == "META":
                m = re.match(r"\s*([A-Z_]+)\s*=\s*(.+)", s.upper())
                if m:
                    meta[m.group(1)] = m.group(2).strip()
            else:
                texts.append((layer, s.strip(), x * k, y * k))
            continue
        if layer == "PLOT":
            pts = _closed_points(e)
            if pts:
                plot = sc(pts)
        elif layer == "ROAD":
            pts = _line_points(e)
            if pts:
                road = sc(pts)
        elif layer.startswith("FLOOR_"):
            pts = _closed_points(e)
            lvl = int(re.sub(r"\D", "", layer) or 0)
            if pts:
                floors.setdefault(lvl, []).append(sc(pts))
        elif layer.startswith("ROOM"):
            pts = _closed_points(e)
            lvl = int(re.sub(r"\D", "", layer) or 0)
            if pts:
                room_polys.append((lvl, sc(pts)))
        elif layer == "WINDOW":
            pts = _line_points(e)
            if pts:
                windows.append(sc(pts))
        elif layer == "DOOR":
            pts = _line_points(e)
            if pts:
                doors.append(sc(pts))

    if not plot:
        raise DXFReadError("No closed polyline on layer PLOT; the plot boundary is required.")
    if not floors.get(0):
        raise DXFReadError("No closed polyline on layer FLOOR_0; the ground-floor footprint is required.")
    if not road:
        warnings.append("No ROAD line; the front edge was taken as the plot's lowest edge.")
        conf = min(conf, 0.9)

    floor_list = []
    for lvl, polys in sorted(floors.items()):
        # if several polylines on one level, keep the largest (outer) one
        best = max(polys, key=lambda p: Polygon(p).area)
        floor_list.append(Floor(level=lvl, polygon=best))

    rooms: list[Room] = []
    win_lines = [LineString(w) for w in windows]
    for i, (lvl, pts) in enumerate(room_polys):
        poly = Polygon(pts)
        label = None
        for layer, s, x, y in texts:
            if poly.contains(SPoint(x, y)):
                label = s
                break
        if label is None:
            label = f"Unlabelled room {i + 1}"
            warnings.append(f"Room {i + 1} on level {lvl} has no label; type unknown.")
        nwin = sum(1 for w in win_lines if poly.exterior.distance(w) < 0.6)
        rooms.append(
            Room(id=f"R{i + 1}", name=label, type=classify_room(label), level=lvl, polygon=pts, windows=nwin)
        )

    return PlanGraph(
        source="dxf",
        plot=plot,
        road=road,
        floors=floor_list,
        rooms=rooms,
        windows=windows,
        doors=doors,
        meta=meta,
        warnings=warnings,
        extraction_confidence=conf,
    )
