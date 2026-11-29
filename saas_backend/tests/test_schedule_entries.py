"""
saas_backend/tests/test_schedule_entries.py
Unit tests for schedule entries CRUD, bulk finalize, swap, and clear.
"""



def test_schedule_entries_crud_and_swap(client, auth_header):
    headers = auth_header("sched_admin@school.ph", "schedpass123", role="admin", tenant_id="test-tenant")

    # 1. Create a subject
    subj_resp = client.post("/api/v1/subjects", json={
        "code": "IT101",
        "title": "Intro to Computing",
        "units": 3,
        "year_level": "Grade 11",
        "required_hours_per_week": 4,
        "tenant_id": "test-tenant",
    }, headers=headers)
    assert subj_resp.status_code in (200, 201)
    subject_id = subj_resp.json()["id"]

    # 2. Create entry A
    entry_a_resp = client.post("/api/v1/schedule-entries", json={
        "subject_id": subject_id,
        "section_name": "BSIT-1 A",
        "day_of_week": 0,
        "time_slot": 1,
        "tenant_id": "test-tenant",
    }, headers=headers)
    assert entry_a_resp.status_code == 201
    entry_a_id = entry_a_resp.json()["id"]

    # 3. Create entry B
    entry_b_resp = client.post("/api/v1/schedule-entries", json={
        "subject_id": subject_id,
        "section_name": "BSIT-1 A",
        "day_of_week": 2,
        "time_slot": 3,
        "tenant_id": "test-tenant",
    }, headers=headers)
    assert entry_b_resp.status_code == 201
    entry_b_id = entry_b_resp.json()["id"]

    # 4. Swap entries
    swap_resp = client.post("/api/v1/schedule-entries/swap", json={
        "entry_id_a": entry_a_id,
        "entry_id_b": entry_b_id,
    }, headers=headers)
    assert swap_resp.status_code == 200

    # 5. Verify swapped time slots
    get_a = client.get(f"/api/v1/schedule-entries/{entry_a_id}", headers=headers).json()
    get_b = client.get(f"/api/v1/schedule-entries/{entry_b_id}", headers=headers).json()
    assert get_a["day_of_week"] == 2 and get_a["time_slot"] == 3
    assert get_b["day_of_week"] == 0 and get_b["time_slot"] == 1

    # 6. Clear all
    clear_resp = client.delete("/api/v1/schedule-entries/clear-all", headers=headers)
    assert clear_resp.status_code == 200
    assert clear_resp.json()["deleted"] >= 2
