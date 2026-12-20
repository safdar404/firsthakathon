"""Live help desk: offline answers, application lookup, complaints, and Claude tool use (scripted)."""
from app.agents import llm
from tests.test_api import client


def chat(text, lang="en", history=None):
    msgs = (history or []) + [{"role": "user", "content": text}]
    r = client.post("/api/help/chat", json={"messages": msgs, "lang": lang})
    assert r.status_code == 200, r.text
    return r.json()


def test_offline_answers_rules_faq_and_lookup():
    a = chat("What is the rear space for a 10 marla plot?")
    assert "rear" in a["reply"].lower() and "7 ft" in a["reply"] and a["citations"]
    assert "side" not in a["reply"].lower()  # side space does not apply to 10 marla
    assert "officer" in chat("Does this app approve my plan?")["reply"].lower()
    assert chat("کیا یہ منظوری دیتا ہے؟ منظوری", lang="ur")["reply"].startswith("نہیں")
    sid = client.post("/api/submissions", data={"sample_id": "lda-10-marla-room-issues", "declared_marla": 10}).json()["id"]
    a = chat(f"What is the status of {sid}?")
    assert sid in a["reply"] and a["actions"][0]["type"] == "application"


def test_complaint_form_and_officer_workflow():
    r = client.post("/api/help/tickets", json={"name": "Ali", "contact": "0300-1234567", "description": "My upload keeps failing with an error.", "category": "technical"})
    t = r.json()
    assert r.status_code == 200 and t["id"].startswith("HD-") and t["status"] == "open"
    assert client.post(f"/api/help/tickets/{t['id']}/status", json={"status": "resolved", "officer": "Help Officer"}).status_code == 422
    r = client.post(f"/api/help/tickets/{t['id']}/status", json={"status": "resolved", "officer": "Help Officer", "note": "Asked to re-save the DXF in R2010 format."})
    assert r.json()["status"] == "resolved" and len(r.json()["history"]) == 2
    assert "contact" not in client.get(f"/api/help/tickets/{t['id']}").json()


def test_claude_files_complaint_with_tools(monkeypatch):
    turns = {"n": 0}

    def fake(system, messages, tools, max_tokens=700):
        turns["n"] += 1
        if turns["n"] == 1:
            return {"content": [{"type": "tool_use", "id": "a", "name": "file_complaint",
                                 "input": {"name": "Sara", "contact": "sara@example.com", "description": "Officer has not replied for two weeks.", "category": "officer"}}]}
        ref = next(c for c in messages[-1]["content"])["content"]
        return {"content": [{"type": "text", "text": f"Done. Your complaint is registered. {ref[:60]}"}]}

    monkeypatch.setattr(llm, "supports_tools", lambda: True)
    monkeypatch.setattr(llm, "chat_tools", fake)
    a = chat("I want to complain, I am Sara, sara@example.com, the officer has not replied for two weeks")
    assert a["actions"] and a["actions"][0]["type"] == "ticket"
    tickets = client.get("/api/help/tickets").json()
    assert any(t["id"] == a["actions"][0]["id"] and t["channel"] == "assistant" for t in tickets)
