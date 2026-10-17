import httpx
from app.main import app

def test_api():
    from starlette.testclient import TestClient
    client = TestClient(app)
    
    # 1. Health
    r = client.get("/health")
    assert r.status_code == 200, r.text
    print("Health check OK:", r.json())
    
    # 2. Overview Analytics
    r = client.get("/api/v1/analytics/overview")
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["total_calls"] == 1842
    assert data["ai_completed"] == 1426
    assert data["ai_human_transfers"] == 186
    print("Analytics overview OK:", data)
    
    # 3. AI Performance
    r = client.get("/api/v1/analytics/ai-performance")
    assert r.status_code == 200, r.text
    print("AI performance OK, funnel length:", len(r.json()["funnel_metrics"]))
    
    # 4. Calls
    r = client.get("/api/v1/calls")
    assert r.status_code == 200, r.text
    calls = r.json()
    assert len(calls) > 0
    print("Calls listed OK, count:", len(calls))
    
    # 5. Call detail
    call_id = calls[0]["id"]
    r = client.get(f"/api/v1/calls/{call_id}")
    assert r.status_code == 200, r.text
    print("Call detail OK:", r.json()["call_code"])
    
    # 6. Recording signed URL
    r = client.get(f"/api/v1/calls/{call_id}/recording")
    assert r.status_code == 200, r.text
    print("Recording URL OK:", r.json()["playback_url"])
    
    # 7. Leads & Timeline
    r = client.get("/api/v1/leads")
    assert r.status_code == 200, r.text
    lead_id = r.json()[0]["id"]
    r = client.get(f"/api/v1/leads/{lead_id}/timeline")
    assert r.status_code == 200, r.text
    print("Lead timeline OK, events:", len(r.json()["timeline"]))
    
    # 8. Appointments
    r = client.get("/api/v1/appointments")
    assert r.status_code == 200, r.text
    print("Appointments OK, count:", len(r.json()))
    
    # 9. Agent config
    r = client.get("/api/v1/agent/config")
    assert r.status_code == 200, r.text
    print("Agent config OK:", r.json()["name"])
    
    print("\nALL BACKEND API TESTS PASSED SUCCESSFULLY!")

if __name__ == "__main__":
    test_api()
