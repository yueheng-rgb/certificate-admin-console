from __future__ import annotations

import csv
import io
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from backend.db import connect
from backend.main import app, certificate_query
from tests.conftest import token


def _course_id(client: TestClient, actor="alice") -> int:
    response = client.get("/api/me", headers=token(actor))
    return response.json()["courses"][0]["id"]


def _seed_certificate_id(client: TestClient, actor="alice") -> int:
    response = client.get("/api/certificates", headers=token(actor))
    assert response.status_code == 200
    return response.json()["items"][0]["id"]


def test_a1_tenant_isolation_and_cross_tenant_bulk_rejected(client):
    east_id = _seed_certificate_id(client, "alice")
    detail = client.get(f"/api/certificates/{east_id}", headers=token("bob"))
    assert detail.status_code == 404

    east_course = _course_id(client, "alice")
    result = client.post(
        "/api/certificates/bulk-issue",
        headers={**token("bob"), "Idempotency-Key": "cross-tenant-attempt"},
        json={"course_id": east_course},
    )
    assert result.status_code == 404
    conn = connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM audit_events WHERE tenant_id='west' AND action='ISSUED'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM certificates WHERE tenant_id='west'").fetchone()[0] == 1
    finally:
        conn.close()


def test_a2_sequential_and_concurrent_retry_issue_once(client, monkeypatch):
    course_id = _course_id(client)
    payload = {"course_id": course_id}
    headers = {**token(), "Idempotency-Key": "a2-same-logical-operation"}
    first = client.post("/api/certificates/bulk-issue", headers=headers, json=payload)
    assert first.status_code == 200

    def retry():
        response = client.post("/api/certificates/bulk-issue", headers=headers, json=payload)
        return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: retry(), range(4)))
    assert all(status == 200 for status, _ in results)
    assert all(body["operation_id"] == first.json()["operation_id"] for _, body in results)

    conn = connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM certificates WHERE tenant_id='east'").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM audit_events WHERE tenant_id='east' AND action='ISSUED'").fetchone()[0] == 2
    finally:
        conn.close()


def test_a3_idempotency_key_reuse_with_different_payload_returns_409(client):
    course_id = _course_id(client)
    headers = {**token(), "Idempotency-Key": "a3-misuse"}
    assert client.post("/api/certificates/bulk-issue", headers=headers, json={"course_id": course_id}).status_code == 200
    response = client.post("/api/certificates/bulk-issue", headers=headers, json={"course_id": course_id + 999})
    assert response.status_code == 409


def test_a4_eligible_and_ineligible_learner_outcomes(client):
    course_id = _course_id(client)
    response = client.post(
        "/api/certificates/bulk-issue",
        headers={**token(), "Idempotency-Key": "a4-outcomes"},
        json={"course_id": course_id},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["summary"] == {"issued": 1, "skipped": 2, "failed": 0}
    statuses = {row["learner"]: row["status"] for row in data["outcomes"]}
    assert statuses == {"Alex Lee": "skipped", "Priya Shah": "issued", "Sam Taylor": "skipped"}


def test_a5_same_utc_timestamp_displays_tenant_local_dates(client):
    east = client.get("/api/certificates", headers=token("alice")).json()["items"][0]
    west = client.get("/api/certificates", headers=token("bob")).json()["items"][0]
    assert east["issued_at"] == west["issued_at"] == "2026-01-10T13:30:00Z"
    assert east["issued_local_datetime"] == "2026-01-11T00:30+11:00"
    assert west["issued_local_datetime"] == "2026-01-10T21:30+08:00"
    assert east["issued_local_date"] == "2026-01-11"
    assert west["issued_local_date"] == "2026-01-10"
    east_csv = client.get("/api/certificates/export.csv", headers=token("alice"))
    west_csv = client.get("/api/certificates/export.csv", headers=token("bob"))
    east_row = next(csv.DictReader(io.StringIO(east_csv.content.decode("utf-8-sig"))))
    west_row = next(csv.DictReader(io.StringIO(west_csv.content.decode("utf-8-sig"))))
    assert east_row["tenant_local_issue_date"] == "2026-01-11"
    assert west_row["tenant_local_issue_date"] == "2026-01-10"


def test_a6_export_100k_stable_and_list_works_while_cursor_is_open(client):
    # Build the specified load dataset in this isolated test database.
    import os
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    subprocess.run([sys.executable, str(root / "scripts" / "generate_100k.py"), "--tenant", "east", "--count", "100000"],
                   cwd=root, env=env, check=True, capture_output=True, text=True)

    started = time.monotonic()
    first = client.get("/api/certificates/export.csv?sort=issued_at&order=asc", headers=token())
    first_elapsed = time.monotonic() - started
    second = client.get("/api/certificates/export.csv?sort=issued_at&order=asc", headers=token())
    assert first_elapsed < 60, f"100k export exceeded 60 seconds: {first_elapsed:.2f}s"
    assert first.status_code == second.status_code == 200
    first_rows = list(csv.DictReader(io.StringIO(first.content.decode("utf-8-sig"))))
    second_rows = list(csv.DictReader(io.StringIO(second.content.decode("utf-8-sig"))))
    assert len(first_rows) == len(second_rows) == 100001  # one demo certificate + 100,000 generated
    first_serials = [r["serial_number"] for r in first_rows]
    second_serials = [r["serial_number"] for r in second_rows]
    assert first_serials == second_serials
    generated_serials = [s for s in first_serials if s.startswith("A6-EAST-")]
    assert generated_serials == [f"A6-EAST-{i:06d}" for i in range(1, 100001)]

    filtered = client.get("/api/certificates/export.csv?q=A6%20Export%20Learner%200000&sort=issued_at&order=asc", headers=token())
    filtered_rows = list(csv.DictReader(io.StringIO(filtered.content.decode("utf-8-sig"))))
    assert len(filtered_rows) == 99

    # Keep a read cursor open as an export does; WAL allows a concurrent list request.
    conn = connect()
    sql, values = certificate_query("east", "", "issued_at", "asc")
    cursor = conn.execute(sql, values)
    assert cursor.fetchmany(5)
    list_response = client.get("/api/certificates?page=1&page_size=10", headers=token())
    assert list_response.status_code == 200
    assert list_response.json()["total"] == 100001
    conn.close()


def test_a7_repeated_revocation_writes_one_audit_event(client):
    cert_id = _seed_certificate_id(client)
    first = client.post(f"/api/certificates/{cert_id}/revoke", headers=token())
    second = client.post(f"/api/certificates/{cert_id}/revoke", headers=token())
    assert first.status_code == second.status_code == 200
    assert first.json()["already_revoked"] is False
    assert second.json()["already_revoked"] is True
    conn = connect()
    try:
        count = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE tenant_id='east' AND certificate_id=? AND action='REVOKED'",
            (cert_id,),
        ).fetchone()[0]
        assert count == 1
    finally:
        conn.close()
