"""Plan graph: the single, unit-normalised representation every input is converted to.

All lengths are in feet, all areas in square feet. The rules engine reads ONLY this
structure, so DXF, JSON and (future) vision-extracted plans are checked identically.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

Point = list[float]  # [x, y] in feet


class Floor(BaseModel):
    level: int  # 0 = ground floor
    polygon: list[Point]


class Room(BaseModel):
    id: str
    name: str
    type: str  # bedroom, drawing, lounge, dining, kitchen, bath, store, garage, stair, other
    level: int = 0
    polygon: list[Point]
    windows: int = 0

    @property
    def habitable(self) -> bool:
        return self.type in HABITABLE


HABITABLE = {"bedroom", "drawing", "lounge", "dining"}

ROOM_KEYWORDS = [
    ("bedroom", ["bed", "master", "guest room"]),
    ("drawing", ["drawing", "living"]),
    ("lounge", ["lounge", "tv", "family"]),
    ("dining", ["dining"]),
    ("kitchen", ["kitchen"]),
    ("bath", ["bath", "toilet", "wc", "washroom"]),
    ("store", ["store", "storage"]),
    ("garage", ["garage", "porch", "car"]),
    ("stair", ["stair"]),
]


def classify_room(label: str) -> str:
    low = label.lower()
    for rtype, words in ROOM_KEYWORDS:
        if any(w in low for w in words):
            return rtype
    return "other"


class PlanGraph(BaseModel):
    units: str = "ft"
    source: str = "dxf"
    plot: list[Point]
    road: Optional[list[Point]] = None  # a line (2+ points) marking the road side
    floors: list[Floor] = Field(default_factory=list)
    rooms: list[Room] = Field(default_factory=list)
    windows: list[list[Point]] = Field(default_factory=list)
    doors: list[list[Point]] = Field(default_factory=list)
    meta: dict[str, str] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    extraction_confidence: float = 0.98

    def floor(self, level: int) -> Optional[Floor]:
        for f in self.floors:
            if f.level == level:
                return f
        return None
