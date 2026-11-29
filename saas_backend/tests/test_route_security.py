import subprocess
import sys

import pytest

from app.models.entities import ConflictLog


def test_import_routes_support_strict_fastapi_query_signature():
    script = """
import fastapi

query = fastapi.Query

def strict_query(default=None):
    return query(default)

fastapi.Query = strict_query
import app.api.routes_imports
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "method,path,kwargs",
    [
        ("get", "/api/v1/conflicts", {}),
        ("post", "/api/v1/conflicts/1/resolve", {"json": {}}),
        ("delete", "/api/v1/conflicts/1", {}),
        ("get", "/api/v1/reports/sf7", {}),
        ("get", "/api/v1/reports/teacher-load", {}),
        ("post", "/api/v1/chat", {"json": {"message": "hello"}}),
        ("post", "/api/v1/interpret", {"json": {"request": "Build Grade 9"}}),
        (
            "post",
            "/api/v1/imports/faculty",
            {"files": {"file": ("faculty.csv", b"name,department,employment_type\nA,General,Full-time\n")}},
        ),
        (
            "post",
            "/api/v1/imports/rooms",
            {"files": {"file": ("rooms.csv", b"room_number,capacity,floor\n101,40,1\n")}},
        ),
        (
            "post",
            "/api/v1/imports/subjects",
            {"files": {"file": ("subjects.csv", b"code,title,units,year_level,required_hours_per_week\nENG,English,1,Grade 9,5\n")}},
        ),
        (
            "post",
            "/api/v1/imports/csv?resource_type=faculty",
            {"files": {"file": ("faculty.csv", b"name,department,employment_type\nA,General,Full-time\n")}},
        ),
        ("post", "/api/v1/demo/import-pdf", {"params": {"preset": "grade10"}}),
    ],
)
def test_protected_routes_reject_anonymous_requests(client, method, path, kwargs):
    response = getattr(client, method)(path, **kwargs)
    assert response.status_code == 401


def test_reports_use_authenticated_tenant(client, auth_header):
    headers = auth_header("reports@school.ph", "password", role="viewer", tenant_id="tenant-a")

    mismatch = client.get(
        "/api/v1/reports/teacher-load?tenant_id=tenant-b",
        headers=headers,
    )
    assert mismatch.status_code == 403

    response = client.get("/api/v1/reports/teacher-load", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"tenant_id": "tenant-a", "teacher_load": {}}


def test_conflicts_are_scoped_to_authenticated_tenant(client, db_session, auth_header):
    own = ConflictLog(
        conflict_type="room",
        severity="error",
        message="Own tenant conflict",
        affected_entries=[],
        tenant_id="tenant-a",
    )
    foreign = ConflictLog(
        conflict_type="room",
        severity="error",
        message="Foreign tenant conflict",
        affected_entries=[],
        tenant_id="tenant-b",
    )
    db_session.add_all([own, foreign])
    db_session.commit()
    headers = auth_header("conflicts@school.ph", "password", role="admin", tenant_id="tenant-a")

    mismatch = client.get("/api/v1/conflicts?tenant_id=tenant-b", headers=headers)
    assert mismatch.status_code == 403

    response = client.get("/api/v1/conflicts", headers=headers)
    assert response.status_code == 200
    assert [row["id"] for row in response.json()] == [own.id]
    assert [row["message"] for row in response.json()] == ["Own tenant conflict"]


def test_foreign_conflicts_cannot_be_resolved_or_deleted(client, db_session, auth_header):
    foreign = ConflictLog(
        conflict_type="room",
        severity="error",
        message="Foreign tenant conflict",
        affected_entries=[],
        tenant_id="tenant-b",
    )
    db_session.add(foreign)
    db_session.commit()
    headers = auth_header("conflict-admin@school.ph", "password", role="admin", tenant_id="tenant-a")

    resolved = client.post(
        f"/api/v1/conflicts/{foreign.id}/resolve",
        json={"resolved_by": "intruder"},
        headers=headers,
    )
    assert resolved.status_code == 404

    deleted = client.delete(f"/api/v1/conflicts/{foreign.id}", headers=headers)
    assert deleted.status_code == 404

    db_session.refresh(foreign)
    assert foreign.is_resolved is False
    assert foreign.resolved_by is None


def test_viewer_cannot_resolve_conflicts(client, db_session, auth_header):
    conflict = ConflictLog(
        conflict_type="room",
        severity="error",
        message="Viewer cannot resolve",
        affected_entries=[],
        tenant_id="tenant-a",
    )
    db_session.add(conflict)
    db_session.commit()
    headers = auth_header("viewer@school.ph", "password", role="viewer", tenant_id="tenant-a")

    response = client.post(
        f"/api/v1/conflicts/{conflict.id}/resolve",
        json={},
        headers=headers,
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/api/v1/chat", {"message": "hello", "tenant_id": "tenant-b"}),
        (
            "/api/v1/interpret",
            {"request": "Build Grade 9", "tenant_id": "tenant-b"},
        ),
    ],
)
def test_ai_rejects_foreign_payload_tenant(client, auth_header, path, payload):
    headers = auth_header("ai@school.ph", "password", role="viewer", tenant_id="tenant-a")
    response = client.post(path, json=payload, headers=headers)
    assert response.status_code == 403


def test_authorized_user_can_validate_csv(client, auth_header):
    headers = auth_header("imports@school.ph", "password", role="scheduler", tenant_id="tenant-a")
    response = client.post(
        "/api/v1/imports/faculty",
        files={
            "file": (
                "faculty.csv",
                b"name,department,employment_type\nA,General,Full-time\n",
            )
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["success"] is True
    assert response.json()["rows_parsed"] == 1


def test_authorized_user_can_import_pdf_preset(client, auth_header):
    headers = auth_header("pdf@school.ph", "password", role="admin", tenant_id="tenant-a")
    response = client.post(
        "/api/v1/demo/import-pdf?preset=grade10",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["gradeLevel"] == "Grade 10"


def test_static_demo_catalog_remains_public(client):
    metadata = client.get("/api/v1/demo/bsanhs-meta")
    presets = client.get("/api/v1/demo/pdf-presets")
    assert metadata.status_code == 200
    assert presets.status_code == 200
