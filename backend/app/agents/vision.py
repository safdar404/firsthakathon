"""Vision Drawing Reader: a scanned or PDF house plan -> PlanGraph, read by a vision LLM.

Measurements read from a scan are never trusted on their own: the orchestrator turns every
"fail" into "likely fail" and sends the plan to an officer (scans cannot be auto-rejected).
"""
from __future__ import annotations

import io

from shapely.geometry import LineString, Polygon

from ..geometry.plan import Floor, PlanGraph, Room, classify_room
from . import llm

MAX_EDGE = 1568  # longest image edge the vision model handles without downscaling

SYSTEM = (
    "You are a drafting technician digitising a Pakistani house plan drawing for a building-control check. "
    "Read ONLY what the drawing shows. Use the written dimensions (feet and inches, e.g. 35'-0\", or marla/kanal notes) to set the scale. "
    "Output coordinates in FEET in a local frame: origin at the bottom-left corner of the plot, x to the right, y up the page. "
    "If no dimension or scale is written, set scale_found to false and still describe the rooms. Never invent dimensions."
)

PROMPT = """Return ONLY JSON with this shape:
{
  "scale_found": true,
  "confidence": 0.0-1.0,
  "plot": [[x,y], ...],                      // plot boundary
  "road": [[x,y],[x,y]] or null,             // segment along the road side, if marked
  "floors": [{"level": 0, "polygon": [[x,y], ...]}],   // ground-floor built footprint; add level 1.. only if separate floor plans are shown
  "rooms": [{"name": "Bedroom 1", "level": 0, "polygon": [[x,y], ...]}],
  "windows": [[[x,y],[x,y]], ...],           // window openings as short segments on walls
  "meta": {"STOREYS": "2", "HEIGHT": "30"},  // only if written on the drawing
  "notes": "anything unclear"
}"""


def prepare_image(raw: bytes, ext: str) -> bytes:
    """PDF page 1 or any image -> JPEG no larger than MAX_EDGE."""
    from PIL import Image

    if ext == ".pdf":
        import pymupdf

        doc = pymupdf.open(stream=raw, filetype="pdf")
        pix = doc[0].get_pixmap(dpi=150)
        raw = pix.tobytes("png")
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    img.thumbnail((MAX_EDGE, MAX_EDGE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=88)
    return out.getvalue()


def _pts(v) -> list[list[float]]:
    return [[float(p[0]), float(p[1])] for p in v]


def to_plan(data: dict) -> PlanGraph:
    """Validate the model's JSON and build a PlanGraph (raises ValueError if unusable)."""
    if not data.get("scale_found"):
        raise ValueError("No scale or dimensions could be read from the drawing.")
    plot = _pts(data["plot"])
    if len(plot) < 3 or Polygon(plot).area < 100:
        raise ValueError("Plot boundary not readable.")
    floors = [Floor(level=int(f.get("level", 0)), polygon=_pts(f["polygon"])) for f in data.get("floors", []) if len(f.get("polygon", [])) >= 3]
    if not any(f.level == 0 for f in floors):
        raise ValueError("Ground-floor footprint not readable.")
    windows = [_pts(w) for w in data.get("windows", []) if len(w) >= 2]
    win_lines = [LineString(w) for w in windows]
    rooms = []
    for i, r in enumerate(data.get("rooms", [])):
        if len(r.get("polygon", [])) < 3:
            continue
        poly = _pts(r["polygon"])
        name = str(r.get("name") or f"Room {i + 1}")
        nwin = sum(1 for w in win_lines if Polygon(poly).exterior.distance(w) < 0.6)
        rooms.append(Room(id=f"R{i + 1}", name=name, type=classify_room(name), level=int(r.get("level", 0)), polygon=poly, windows=nwin))
    conf = max(0.0, min(float(data.get("confidence", 0.7)), 1.0))
    warnings = ["Read from a scanned drawing by AI vision; an officer must confirm the measurements."]
    if data.get("notes"):
        warnings.append(f"Vision notes: {str(data['notes'])[:300]}")
    return PlanGraph(
        source="vision",
        plot=plot,
        road=_pts(data["road"]) if data.get("road") else None,
        floors=floors,
        rooms=rooms,
        windows=windows,
        meta={str(k).upper(): str(v) for k, v in (data.get("meta") or {}).items() if v not in (None, "")},
        warnings=warnings,
        # statuses are computed (so likely failures show), then downgraded to review by the orchestrator
        extraction_confidence=max(0.86, conf) if conf >= 0.5 else conf,
    )


def read_plan(raw: bytes, ext: str) -> tuple[PlanGraph, dict]:
    img = prepare_image(raw, ext)
    text, meta = llm.complete_vision(SYSTEM, PROMPT, img, "image/jpeg")
    data = llm.extract_json(text)
    meta["model_confidence"] = data.get("confidence")
    return to_plan(data), meta
