"""Site location checks for the Location Agent.

Jurisdiction areas are APPROXIMATE bounding boxes for the hackathon (city/district extents).
A production system replaces them with the authorities' official boundary polygons in PostGIS.
"""
from __future__ import annotations

import math

PAKISTAN_BBOX = (23.6, 60.8, 37.1, 77.9)  # min_lat, min_lng, max_lat, max_lng (approx.)

JURISDICTIONS = {
    "LDA": {"name": "Lahore Development Authority", "bbox": (31.18, 73.95, 31.80, 74.72), "center": (31.5204, 74.3587)},
    "CDA": {"name": "Capital Development Authority", "bbox": (33.48, 72.80, 33.82, 73.42), "center": (33.6844, 73.0479)},
    "FDA": {"name": "Faisalabad Development Authority", "bbox": (31.28, 72.90, 31.58, 73.28), "center": (31.4504, 73.1350)},
    "RDA": {"name": "Rawalpindi Development Authority", "bbox": (33.45, 72.88, 33.70, 73.20), "center": (33.5651, 73.0169)},
    "MDA": {"name": "Multan Development Authority", "bbox": (30.08, 71.30, 30.32, 71.62), "center": (30.1575, 71.5249)},
    "DHA": {"name": "Defence Housing Authority (Lahore)", "bbox": (31.40, 74.33, 31.53, 74.50), "center": (31.4697, 74.4071)},
}


def _inside(lat: float, lng: float, bbox) -> bool:
    return bbox[0] <= lat <= bbox[2] and bbox[1] <= lng <= bbox[3]


def haversine_km(a, b) -> float:
    R = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def check_site(site: dict | None, authority: str) -> dict:
    """Returns {'status': PASS|UNSURE|NONE, 'detail': str, ...}."""
    if not site or site.get("lat") is None or site.get("lng") is None:
        return {"status": "NONE", "detail": "No site location was given. The officer should confirm the site."}
    lat, lng = float(site["lat"]), float(site["lng"])
    if not _inside(lat, lng, PAKISTAN_BBOX):
        return {"status": "UNSURE", "detail": f"The pin ({lat:.5f}, {lng:.5f}) is outside Pakistan.", "inside": False}
    j = JURISDICTIONS.get(authority)
    if not j:
        return {"status": "UNSURE", "detail": f"No boundary data for {authority}; the officer should confirm the jurisdiction.", "inside": None}
    inside = _inside(lat, lng, j["bbox"])
    dist = haversine_km((lat, lng), j["center"])
    if inside:
        return {"status": "PASS", "detail": f"Inside the {authority} area (approximate boundary), {dist:.1f} km from the city centre.", "inside": True, "distance_km": round(dist, 1)}
    return {"status": "UNSURE", "detail": f"Outside the approximate {authority} area ({dist:.0f} km from its centre). Check the jurisdiction.", "inside": False, "distance_km": round(dist, 1)}
