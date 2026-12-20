import os
import tempfile

os.environ["ARCHILENS_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["LLM_PROVIDER"] = "none"  # tests never call a paid LLM, even if .env has a key

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

client = TestClient(app)
client.__enter__()  # run startup (seed rule packs)

EXPECT = {
    "lda-10-marla-rear-and-coverage": "NON_COMPLIANT",
    "lda-5-marla-compliant": "COMPLIANT",
    "lda-1-kanal-height-missing": "NEEDS_OFFICER_REVIEW",
    "lda-10-marla-room-issues": "NON_COMPLIANT",
}
DECLARED = {"lda-10-marla-rear-and-coverage": 10, "lda-5-marla-compliant": 5, "lda-1-kanal-height-missing": 20, "lda-10-marla-room-issues": 10}


def submit(sample):
    r = client.post("/api/submissions", data={"sample_id": sample, "authority": "LDA", "declared_marla": DECLARED[sample], "applicant": "Test"})
    assert r.status_code == 200, r.text
    return client.get(f"/api/submissions/{r.json()['id']}").json()


def test_samples_give_expected_verdicts_and_are_repeatable():
    for sample, expected in EXPECT.items():
        a, b = submit(sample), submit(sample)
        assert a["status"] == "awaiting_officer", a["data"].get("error")
        assert a["verdict"] == expected
        # determinism: identical findings on a second run
        strip = lambda s: [(f["rule_id"], f["status"], f["measured"]) for f in s["data"]["findings"]]  # noqa: E731
        assert strip(a) == strip(b)


def test_fix_produces_compliant_revision_without_new_failures():
    s = submit("lda-10-marla-rear-and-coverage")
    assert s["data"]["fix_validation"]["verdict_after"] == "COMPLIANT"
    assert s["data"]["fix_validation"]["new_failures"] == []
    r = client.post(f"/api/submissions/{s['id']}/apply-fix")
    rev = client.get(f"/api/submissions/{r.json()['id']}").json()
    assert rev["verdict"] == "COMPLIANT" and rev["revision"] == 2


def test_officer_rules_and_audit_chain():
    s = submit("lda-10-marla-room-issues")
    r = client.post(f"/api/submissions/{s['id']}/decision", json={"officer": "Officer A", "decision": "approve"})
    assert r.status_code == 422  # non-compliant approval needs override reasons
    r = client.post(f"/api/submissions/{s['id']}/decision", json={"officer": "Officer A", "decision": "return", "remarks": "See objections"})
    assert r.status_code == 200 and r.json()["status"] == "returned"
    rv = submit("lda-1-kanal-height-missing")
    flagged = [f["rule_id"] for f in rv["data"]["findings"] if f["status"] == "UNSURE"]
    r = client.post(f"/api/submissions/{rv['id']}/decision", json={"officer": "Officer B", "decision": "approve", "remarks": "ok"})
    assert r.status_code == 422
    r = client.post(f"/api/submissions/{rv['id']}/decision",
                    json={"officer": "Officer B", "decision": "approve", "remarks": "Height checked on elevation: 34 ft", "reviewed_items": flagged})
    assert r.status_code == 200
    v = client.get("/api/audit/verify").json()
    assert v["valid"] and v["checked"] > 10


def test_report_chat_and_rule_extraction():
    s = submit("lda-10-marla-rear-and-coverage")
    pdf = client.get(f"/api/submissions/{s['id']}/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    assert client.get(f"/api/submissions/{s['id']}/fixed.dxf").status_code == 200
    a = client.post(f"/api/submissions/{s['id']}/chat", json={"question": "How much rear space is required?", "lang": "en"}).json()
    assert a["citations"] and a["citations"][0]["rule_id"] == "LDA-REAR-01"
    ex = client.post("/api/rules/extract", json={"text": "For plots of 10 marla the maximum ground coverage shall be 65% of the plot area. The rear space shall be 7 feet."}).json()
    metrics = {d["metric"] for d in ex["drafts"]}
    assert {"coverage_ratio", "rear_setback"} <= metrics
    d = next(x for x in ex["drafts"] if x["metric"] == "rear_setback")
    r = client.post(f"/api/rules/drafts/{d['id']}/approve", json={"planner": "Planner X", "band_ids": ["B3"]})
    assert r.status_code == 200 and "+r" in r.json()["pack_version"]


def test_location_agent_and_activity():
    r = client.post("/api/submissions", data={"sample_id": "lda-5-marla-compliant", "authority": "LDA", "declared_marla": 5, "lat": 31.4697, "lng": 74.2728})
    s = client.get(f"/api/submissions/{r.json()['id']}").json()
    loc = next(f for f in s["data"]["findings"] if f["rule_id"] == "LOC-01")
    assert loc["status"] == "PASS" and s["verdict"] == "COMPLIANT"
    r = client.post("/api/submissions", data={"sample_id": "lda-5-marla-compliant", "authority": "LDA", "declared_marla": 5, "lat": 33.68, "lng": 73.04})
    s = client.get(f"/api/submissions/{r.json()['id']}").json()
    assert s["verdict"] == "NEEDS_OFFICER_REVIEW"  # Islamabad pin on an LDA application
    seeded = client.post("/api/demo/seed").json()["created"]
    assert len(seeded) == 12
    act = client.get("/api/activity").json()
    assert len(act["points"]) >= 12 and act["events"]
