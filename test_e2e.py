"""
Test script: Sources candidates, sends invite to krishna.patil@diacto.com,
and prints tracking links. Does NOT auto-click anything — you test manually.
"""

import requests

BASE_URL = "http://127.0.0.1:8000"

def main():
    # Check server
    try:
        r = requests.get(f"{BASE_URL}/docs", timeout=3)
        assert r.status_code == 200
    except Exception:
        print("Server not running! Start it with: uvicorn main:app --port 8000")
        return

    print("Server is running.\n")

    # ── Step 1: Source candidates ──
    print("=" * 50)
    print("STEP 1: Source Candidates")
    print("=" * 50)

    r = requests.post(f"{BASE_URL}/jobs/JOB-TEST-001/source", json={
        "job_description": "Senior Python Developer with FastAPI and cloud experience.",
        "keywords": "python fastapi senior developer",
        "num_candidates": 5,
    })
    data = r.json()
    print(f"Status: {r.status_code}")
    print(f"Message: {data.get('message')}")
    candidates = data.get("candidates", [])
    for c in candidates:
        print(f"  -> {c['name']} | {c['email']} | Score: {c['rank_score']}")

    # ── Step 2: Send invite ──
    print("\n" + "=" * 50)
    print("STEP 2: Send Invite to krishna.patil@diacto.com")
    print("=" * 50)

    r = requests.post(f"{BASE_URL}/jobs/JOB-TEST-001/invites", json={
        "emails": ["krishna.patil@diacto.com"]
    })
    data = r.json()
    print(f"Status: {r.status_code}")
    print(f"Message: {data.get('message')}")

    for res in data.get("results", []):
        links = res.get("tracking_links", {})
        print(f"\n  Invite ID: #{res['invite_id']}")
        print(f"  Email sent: {res['email_sent']}")
        print(f"  Status: {res['status']}")
        print(f"\n  --- CLICK THESE LINKS TO TEST ---")
        print(f"  Apply:          {links['apply']}")
        print(f"  Not Interested: {links['not_interested']}")

    # ── Step 3: Show dashboard link ──
    print("\n" + "=" * 50)
    print("STEP 3: Check Dashboard")
    print("=" * 50)
    print(f"\n  Open dashboard: {BASE_URL}/dashboard")
    print(f"  (Status should show 'sent' until you click a link above)")
    print()

if __name__ == "__main__":
    main()
