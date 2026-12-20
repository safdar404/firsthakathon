"""Agentic features tested with scripted LLM replies (no API key, no network)."""
import json

import pytest

from app.agents import llm
from tests.test_api import client  # reuses the app + temp database


def _get(sid):
    return client.get(f"/api/submissions/{sid}").json()


def _submit(sample, marla, **extra):
    r = client.post("/api/submissions", data={"sample_id": sample, "authority": "LDA", "declared_marla": marla, **extra})
    assert r.status_code == 200, r.text
    return _get(r.json()["id"])


def test_supervisor_tool_use_with_guardrails_and_safety_net(monkeypatch):
    script = [
        ("I will start with intake.", ["intake_application"]),
        ("Trying to route early.", ["route_to_officer"]),          # refused: engine has not run
        ("Read and measure the drawing.", ["read_drawing", "measure_geometry"]),
        ("Run the coded rules.", ["run_compliance_engine"]),
        ("Two rules fail; look for fixes.", ["find_fixes"]),
        ("Brief the officer.", ["write_officer_brief"]),
        ("Route it.", ["route_to_officer"]),                         # skips location, explain, letter
    ]
    calls = {"n": 0, "results": []}

    def fake_chat(system, messages, tools, max_tokens=1200):
        if messages and messages[-1]["role"] == "user" and isinstance(messages[-1]["content"], list):
            calls["results"].append(messages[-1]["content"])
        text, names = script[min(calls["n"], len(script) - 1)]
        calls["n"] += 1
        blocks = [{"type": "text", "text": text}]
        for i, n in enumerate(names):
            inp = {"brief": "Non-compliant: coverage 76.9% vs 65% and rear space 5 ft vs 7 ft. A corrected layout passes. Return with objections."} if n == "write_officer_brief" else {}
            blocks.append({"type": "tool_use", "id": f"t{calls['n']}{i}", "name": n, "input": inp})
        return {"content": blocks, "stop_reason": "tool_use"}

    monkeypatch.setattr(llm, "supports_tools", lambda: True)
    monkeypatch.setattr(llm, "chat_tools", fake_chat)
    s = _submit("lda-10-marla-rear-and-coverage", 10)
    d = s["data"]
    assert s["verdict"] == "NON_COMPLIANT"                      # decided by the engine, same as without AI
    assert d["supervisor"]["mode"] == "agentic"
    assert set(d["supervisor"]["safety_net"]) == {"location", "explain", "letter"}
    early = json.loads(calls["results"][1][0]["content"])
    assert "error" in early                                     # guardrail refused routing before the engine
    assert d["officer_brief"]["text"].startswith("Non-compliant")
    assert "Subject: Objections" in d["objection_letter"]["en"] and d["objection_letter"]["ur"]
    thoughts = [e for e in d["events"] if e["agent"] == "Supervisor Agent" and e["title"] == "Decides the next step"]
    assert len(thoughts) >= 5


def test_fixed_workflow_also_writes_brief_and_letter():
    s = _submit("lda-10-marla-room-issues", 10)
    d = s["data"]
    assert d["supervisor"]["mode"] == "fixed"
    assert d["officer_brief"]["engine"] == "template" and "return" in d["officer_brief"]["text"].lower()
    assert "Bedroom 2" in d["objection_letter"]["en"]


SCAN_JSON = {
    "scale_found": True, "confidence": 0.82,
    "plot": [[0, 0], [35, 0], [35, 65], [0, 65]], "road": [[0, -2], [35, -2]],
    "floors": [{"level": 0, "polygon": [[0, 10], [35, 10], [35, 60], [0, 60]]}],
    "rooms": [{"name": "Bed Room 1", "level": 0, "polygon": [[0, 26], [14, 26], [14, 42], [0, 42]]},
              {"name": "TV Lounge", "level": 0, "polygon": [[12, 42], [35, 42], [35, 60], [12, 60]]}],
    "windows": [[[0, 30], [0, 35]], [[20, 60], [28, 60]]],
    "meta": {"STOREYS": "2", "HEIGHT": "30"}, "notes": "",
}


def test_vision_reads_scan_but_never_auto_rejects(monkeypatch):
    monkeypatch.setattr(llm, "complete_vision", lambda *a, **k: (json.dumps(SCAN_JSON), {"provider": "anthropic", "model": "test", "ms": 5}))
    s = _submit("lda-10-marla-scanned", 10)
    d = s["data"]
    assert d["plan"]["source"] == "vision"
    assert s["verdict"] == "NEEDS_OFFICER_REVIEW"
    likely = [f for f in d["findings"] if (f.get("note") or "").startswith("Likely fail")]
    assert {f["base_rule"] for f in likely} >= {"LDA-COV-01", "LDA-REAR-01"}
    assert any(f["rule_id"] == "INPUT-02" for f in d["findings"])


def test_scan_without_vision_model_goes_to_officer():
    s = _submit("lda-10-marla-scanned", 10)
    assert s["verdict"] == "NEEDS_OFFICER_REVIEW"
    assert any(f["rule_id"] == "INPUT-01" for f in s["data"]["findings"])


DESIGN = {"options": [
    {"title": "Widen bedroom 2, enlarge kitchen, add a window",
     "rationale": "Move the bedroom 2 / bath wall 1 ft east; extend the kitchen 2 ft into the lounge; window on bedroom 1's west wall.",
     "ops": [
         {"op": "set_room_polygon", "room_id": "R4", "polygon": [[14, 24], [22, 24], [22, 38], [14, 38]]},
         {"op": "set_room_polygon", "room_id": "R5", "polygon": [[22, 24], [27, 24], [27, 38], [22, 38]]},
         {"op": "set_room_polygon", "room_id": "R7", "polygon": [[0, 38], [8, 38], [8, 44], [0, 44]]},
         {"op": "set_room_polygon", "room_id": "R8", "polygon": [[8, 38], [35, 38], [35, 52], [0, 52], [0, 44], [8, 44]]},
         {"op": "add_window", "room_id": "R3", "segment": [[0, 29], [0, 33]]}]},
    {"title": "Overlapping layout", "rationale": "broken on purpose",
     "ops": [{"op": "set_room_polygon", "room_id": "R4", "polygon": [[10, 24], [22, 24], [22, 38], [10, 38]]}]},
]}


def test_design_fix_agent_proposals_are_rechecked(monkeypatch):
    from app.agents import designer

    real = llm.complete

    def fake_complete(system, user, **k):
        if system == designer.SYSTEM:
            return json.dumps(DESIGN), {"provider": "anthropic", "model": "test", "ms": 3}
        raise llm.LLMUnavailable("only the designer is scripted")

    monkeypatch.setattr(llm, "complete", fake_complete)
    s = _submit("lda-10-marla-room-issues", 10)
    opts = s["data"]["design_fixes"]
    assert opts[0]["valid"] and opts[0]["verdict_after"] == "COMPLIANT"
    assert not opts[1]["valid"] and any("overlaps" in e for e in opts[1]["errors"])
    monkeypatch.setattr(llm, "complete", real)
    r = client.post(f"/api/submissions/{s['id']}/apply-fix?option=design-0")
    assert r.status_code == 200
    rev = _get(r.json()["id"])
    assert rev["verdict"] == "COMPLIANT" and rev["revision"] == 2
    assert client.post(f"/api/submissions/{s['id']}/apply-fix?option=design-1").status_code == 400
