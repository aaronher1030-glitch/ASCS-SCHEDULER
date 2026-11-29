"""
saas_backend/tests/test_demo_seed.py
Tests for BSANHS demo dataset seeding and metadata routes.
"""



def test_get_bsanhs_metadata(client):
    resp = client.get("/api/v1/demo/bsanhs-meta")
    assert resp.status_code == 200
    data = resp.json()
    assert data["school_name"] == "Benigno S. Aquino National High School"
    assert len(data["sections"]) == 30
    assert len(data["period_rows"]) == 11  # 10 periods + 1 recess row
    assert len(data["days"]) == 5


def test_seed_bsanhs_dataset(client, auth_header):
    headers = auth_header("demo_admin@deped.gov.ph", "demopassword123", role="admin", tenant_id="demo-test-tenant")

    # Trigger seeding
    seed_resp = client.post("/api/v1/demo/seed-bsanhs", headers=headers)
    assert seed_resp.status_code == 200
    data = seed_resp.json()
    assert data["sections_count"] == 30
    assert data["schedule_entries_count"] > 1000
    assert data["faculty_count"] > 50
    assert data["rooms_count"] > 30

    # Verify schedule entries are retrievable
    entries_resp = client.get("/api/v1/schedule-entries", headers=headers)
    assert entries_resp.status_code == 200
    entries = entries_resp.json()
    assert len(entries) > 0

    # Verify STE A section entries exist
    ste_a_resp = client.get("/api/v1/schedule-entries?section_name=STE A", headers=headers)
    assert ste_a_resp.status_code == 200
    ste_a_entries = ste_a_resp.json()
    assert len(ste_a_entries) > 0


def test_seed_bsanhs_grade9_dataset(client, auth_header):
    headers = auth_header("demo_admin@deped.gov.ph", "demopassword123", role="admin", tenant_id="demo-test-tenant")

    # Seed Grade 9
    seed_resp = client.post("/api/v1/demo/seed-bsanhs?grade_level=Grade+9", headers=headers)
    assert seed_resp.status_code == 200
    data = seed_resp.json()
    assert data["grade_level"] == "Grade 9"
    assert data["sections_count"] == 35
    assert data["schedule_entries_count"] == 1333
    assert data["faculty_count"] == 71


def test_pdf_presets_endpoint(client):
    resp = client.get("/api/v1/demo/pdf-presets")
    assert resp.status_code == 200
    presets = resp.json().get("presets", [])
    assert len(presets) == 2
    assert presets[0]["id"] == "grade9"
    assert presets[1]["id"] == "grade10"


def test_import_pdf_preset(client, auth_header):
    headers = auth_header("preset_admin@deped.gov.ph", "presetpassword123", role="admin", tenant_id="demo-test-tenant")
    resp = client.post("/api/v1/demo/import-pdf?preset=grade9", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["gradeLevel"] == "Grade 9"
