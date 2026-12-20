"""Generate the demo DXF plans (feet). Run:  python -m app.samples.make_samples"""
from __future__ import annotations

import json
from pathlib import Path

import ezdxf

OUT = Path(__file__).parent


def rect(x1, y1, x2, y2):
    return [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]


def build(name, plot, road, floors, rooms, windows, meta, label=True):
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 2  # feet
    for ln, color in [("PLOT", 7), ("ROAD", 8), ("FLOOR_0", 5), ("FLOOR_1", 4), ("ROOM_0", 3), ("WINDOW", 1), ("META", 2)]:
        doc.layers.add(ln, color=color)
    msp = doc.modelspace()
    msp.add_lwpolyline(plot, close=True, dxfattribs={"layer": "PLOT"})
    msp.add_line(*road, dxfattribs={"layer": "ROAD"})
    for lvl, pts in floors:
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": f"FLOOR_{lvl}"})
    for rname, pts in rooms:
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "ROOM_0"})
        if rname:
            cx = sum(p[0] for p in pts) / 4
            cy = sum(p[1] for p in pts) / 4
            msp.add_text(rname, dxfattribs={"layer": "ROOM_0", "height": 0.8, "insert": (cx - 2, cy)})
    for a, b in windows:
        msp.add_line(a, b, dxfattribs={"layer": "WINDOW"})
    for i, (k, v) in enumerate(meta.items()):
        msp.add_text(f"{k}={v}", dxfattribs={"layer": "META", "height": 1, "insert": (plot[1][0] + 5, 5 + i * 2)})
    doc.saveas(OUT / f"{name}.dxf")


SAMPLES = []


def sample(name, title, description, declared_marla, expected):
    SAMPLES.append(
        {"id": name, "title": title, "description": description, "authority": "LDA", "declared_marla": declared_marla, "expected": expected}
    )


def main():
    # A — 10 marla, rear space too small and coverage too high (fixable by moving the rear wall)
    build(
        "lda-10-marla-rear-and-coverage",
        rect(0, 0, 35, 65),
        ((-5, -2), (40, -2)),
        [(0, rect(0, 10, 35, 60)), (1, rect(0, 10, 35, 60))],
        [
            ("Car Porch", rect(0, 10, 12, 26)),
            ("Drawing Room", rect(12, 10, 35, 26)),
            ("Bedroom 1", rect(0, 26, 14, 42)),
            ("Bath", rect(14, 26, 20, 42)),
            ("Stair", rect(20, 26, 26, 42)),
            ("Bedroom 2", rect(26, 26, 35, 42)),
            ("Kitchen", rect(0, 42, 12, 60)),
            ("TV Lounge", rect(12, 42, 35, 60)),
        ],
        [((20, 10), (26, 10)), ((0, 30), (0, 35)), ((35, 30), (35, 35)), ((3, 60), (8, 60)), ((20, 60), (28, 60))],
        {"STOREYS": 2, "HEIGHT": 30},
    )
    sample(
        "lda-10-marla-rear-and-coverage",
        "10 marla · rear space and coverage",
        "35 × 65 ft plot. The rear wall is 5 ft from the boundary and the ground floor covers about 77% of the plot. The suggested fix moves the rear wall in.",
        10,
        "NON_COMPLIANT",
    )

    # B — 5 marla, compliant
    build(
        "lda-5-marla-compliant",
        rect(0, 0, 25, 45),
        ((-5, -2), (30, -2)),
        [(0, rect(0, 8, 25, 38)), (1, rect(0, 8, 25, 38))],
        [
            ("Drawing Room", rect(0, 8, 14, 20)),
            ("Car Porch", rect(14, 8, 25, 20)),
            ("Bedroom", rect(0, 20, 12, 29)),
            ("Bath", rect(12, 20, 17, 29)),
            ("Kitchen", rect(17, 20, 25, 29)),
            ("TV Lounge", rect(0, 29, 25, 38)),
        ],
        [((4, 8), (9, 8)), ((0, 22), (0, 26)), ((8, 38), (14, 38)), ((25, 22), (25, 25))],
        {"STOREYS": 2, "HEIGHT": 28},
    )
    sample("lda-5-marla-compliant", "5 marla · compliant", "25 × 45 ft plot. A typical double-storey house that meets every rule in the demo pack.", 5, "COMPLIANT")

    # C — 1 kanal, height not annotated -> needs officer review
    build(
        "lda-1-kanal-height-missing",
        rect(0, 0, 50, 90),
        ((-5, -2), (55, -2)),
        [(0, rect(5.5, 15, 44.5, 78)), (1, rect(5.5, 15, 44.5, 78))],
        [
            ("Drawing Room", rect(5.5, 15, 25, 33)),
            ("Car Porch", rect(25, 15, 44.5, 33)),
            ("Master Bedroom", rect(5.5, 33, 20, 51)),
            ("Bath", rect(20, 33, 26, 51)),
            ("Bedroom 2", rect(26, 33, 44.5, 51)),
            ("Kitchen", rect(5.5, 51, 18, 78)),
            ("Family Lounge", rect(18, 51, 44.5, 78)),
        ],
        [((10, 15), (18, 15)), ((5.5, 38), (5.5, 44)), ((44.5, 38), (44.5, 44)), ((8, 78), (14, 78)), ((25, 78), (35, 78))],
        {"STOREYS": 2},
    )
    sample(
        "lda-1-kanal-height-missing",
        "1 kanal · height not annotated",
        "50 × 90 ft plot that meets the setback and coverage rules, but the drawing does not state the building height. It goes to an officer.",
        20,
        "NEEDS_OFFICER_REVIEW",
    )

    # D — 10 marla, room-level design problems (needs a redesign, no automatic fix)
    build(
        "lda-10-marla-room-issues",
        rect(0, 0, 35, 65),
        ((-5, -2), (40, -2)),
        [(0, rect(0, 10, 35, 52)), (1, rect(0, 10, 35, 52))],
        [
            ("Drawing Room", rect(0, 10, 20, 24)),
            ("Car Porch", rect(20, 10, 35, 24)),
            ("Bedroom 1", rect(0, 24, 14, 38)),
            ("Bedroom 2", rect(14, 24, 21, 38)),
            ("Bath", rect(21, 24, 27, 38)),
            ("Store", rect(27, 24, 35, 38)),
            ("Kitchen", rect(0, 38, 6, 44)),
            ("TV Lounge", rect(6, 38, 35, 52)),
        ],
        [((5, 10), (12, 10)), ((17, 24), (19, 24)), ((15, 52), (22, 52))],
        {"STOREYS": 2, "HEIGHT": 30},
    )
    sample(
        "lda-10-marla-room-issues",
        "10 marla · room problems",
        "Setbacks and coverage pass, but one bedroom is 7 ft wide, another has no window and the kitchen is too small. These need a redesign.",
        10,
        "NON_COMPLIANT",
    )

    (OUT / "samples.json").write_text(json.dumps(SAMPLES, indent=2))
    print(f"wrote {len(SAMPLES)} samples to {OUT}")


if __name__ == "__main__":
    main()
