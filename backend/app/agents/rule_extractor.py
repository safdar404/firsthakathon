"""Rule Extraction Agent: legal text -> DRAFT machine rules.

Drafts are never used by the engine until a town planner verifies them. The LLM is
used when available; a pattern-based extractor is the offline fallback.
"""
from __future__ import annotations

import json
import re

from . import llm

METRICS = {
    "coverage_ratio": ("ratio", "<="),
    "far": ("ratio", "<="),
    "front_setback": ("ft", ">="),
    "rear_setback": ("ft", ">="),
    "side_setback": ("ft", ">="),
    "height_ft": ("ft", "<="),
    "storeys": ("count", "<="),
}


def _bands_for_text(snippet: str, pack: dict) -> list[str]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(marla|kanal)", snippet, re.I)
    if not m:
        return []
    marla = float(m.group(1)) * (20 if m.group(2).lower() == "kanal" else 1)
    return [b["id"] for b in pack["bands"] if b["min_marla"] <= marla < b["max_marla"]]


def _pattern_extract(text: str, pack: dict) -> list[dict]:
    drafts = []
    sentences = re.split(r"(?<=[.;\n])\s+", text)
    for s in sentences:
        low = s.lower()
        found = []
        if "coverage" in low:
            m = re.search(r"(\d+(?:\.\d+)?)\s*%", s)
            if m:
                found.append(("coverage_ratio", float(m.group(1)) / 100))
        if "far" in low or "floor area ratio" in low:
            m = re.search(r"1\s*:\s*(\d+(?:\.\d+)?)", s)
            if m:
                found.append(("far", float(m.group(1))))
        for side in ("front", "rear", "side"):
            if side in low or (side == "front" and "building line" in low):
                m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|foot|')", s, re.I)
                if m:
                    found.append((f"{side}_setback", float(m.group(1))))
                    break
        if "height" in low:
            m = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|')", s, re.I)
            if m:
                found.append(("height_ft", float(m.group(1))))
        if "storey" in low or "stories" in low or "floors" in low:
            m = re.search(r"(?:g\s*\+\s*(\d))|(\d)\s*(?:storeys|stories|floors)", low)
            if m:
                found.append(("storeys", int(m.group(1)) + 1 if m.group(1) else int(m.group(2))))
        for metric, val in found:
            unit, op = METRICS[metric]
            drafts.append(
                {
                    "metric": metric,
                    "op": op,
                    "value": val,
                    "unit": unit,
                    "band_ids": _bands_for_text(s, pack),
                    "source_text": s.strip()[:400],
                    "confidence": 0.6,
                }
            )
    return drafts


def extract(text: str, pack: dict) -> dict:
    system = (
        "You convert Pakistani building-regulation text into DRAFT machine-checkable rules for human verification. "
        f"Allowed metrics: {list(METRICS)}. Size bands: {json.dumps(pack['bands'])}. "
        "Only extract numbers that appear in the text. For each rule return metric, op ('<=' or '>='), value "
        "(ratios as decimals, e.g. 65% -> 0.65, FAR 1:4 -> 4), unit, band_ids (list of band ids the text applies to, "
        "empty if unclear), source_text (the exact sentence), confidence 0-1. "
        'Reply ONLY as JSON: {"rules": [...]}'
    )
    try:
        out, meta = llm.complete(system, text[:12000], max_tokens=1500, temperature=0)
        data = llm.extract_json(out)
        rules = [r for r in data.get("rules", []) if r.get("metric") in METRICS]
        return {"drafts": rules, "engine": f"{meta['provider']}:{meta['model']}"}
    except Exception:  # noqa: BLE001
        return {"drafts": _pattern_extract(text, pack), "engine": "pattern-extractor"}
