from __future__ import annotations

import csv
import hashlib
import io
import json
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator, Iterator
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .db import connect, get_db_path, initialize_database, local_date

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    initialize_database()
    yield


app = FastAPI(title="Certificate Admin Console", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_connection() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


class BulkIssueRequest(BaseModel):
    course_id: int = Field(gt=0)


def require_actor(
    x_actor_token: str | None = Header(default=None, alias="X-Actor-Token"),
    conn: sqlite3.Connection = Depends(get_connection),
) -> dict:
    if not x_actor_token:
        raise HTTPException(status_code=401, detail="Missing X-Actor-Token")
    row = conn.execute(
        """SELECT a.id, a.email, a.tenant_id, t.name AS tenant_name, t.timezone
           FROM admins a JOIN tenants t ON t.id = a.tenant_id WHERE a.token = ?""",
        (x_actor_token,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid actor token")
    return dict(row)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def local_datetime(utc_iso: str, timezone_name: str) -> str:
    dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    return dt.astimezone(ZoneInfo(timezone_name)).isoformat(timespec="minutes")


def certificate_query(tenant_id: str, q: str, sort: str, order: str) -> tuple[str, list]:
    sort_columns = {
        "learner": "l.name COLLATE NOCASE",
        "course": "co.title COLLATE NOCASE",
        "serial": "c.serial COLLATE NOCASE",
        "issued_at": "c.issued_local_date",
        "status": "c.status",
    }
    if sort not in sort_columns:
        raise HTTPException(status_code=400, detail=f"Unsupported sort field: {sort}")
    direction = "DESC" if order.lower() == "desc" else "ASC"
    sql = """SELECT c.id, c.tenant_id, c.serial, c.issued_at, c.issued_local_date, c.status,
                    l.name AS learner_name, co.title AS course_title
             FROM certificates c
             JOIN learners l ON l.id = c.learner_id AND l.tenant_id = c.tenant_id
             JOIN courses co ON co.id = c.course_id AND co.tenant_id = c.tenant_id
             WHERE c.tenant_id = ?"""
    params: list = [tenant_id]
    if q.strip():
        like = f"%{q.strip()}%"
        sql += " AND (l.name LIKE ? OR c.serial LIKE ? OR co.title LIKE ?)"
        params.extend([like, like, like])
    sql += f" ORDER BY {sort_columns[sort]} {direction}, c.id ASC"
    return sql, params


def serialize_certificate(row: sqlite3.Row | dict, timezone_name: str) -> dict:
    item = dict(row)
    item["issued_local_datetime"] = local_datetime(item["issued_at"], timezone_name)
    item["issued_local_date"] = local_date(item["issued_at"], timezone_name)
    return item


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/me")
def me(actor: dict = Depends(require_actor), conn: sqlite3.Connection = Depends(get_connection)) -> dict:
    courses = conn.execute(
        "SELECT id, title FROM courses WHERE tenant_id = ? ORDER BY title", (actor["tenant_id"],)
    ).fetchall()
    counts = conn.execute(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active,
                  SUM(CASE WHEN status = 'revoked' THEN 1 ELSE 0 END) AS revoked
           FROM certificates WHERE tenant_id = ?""",
        (actor["tenant_id"],),
    ).fetchone()
    return {
        "actor": {"email": actor["email"], "tenant_id": actor["tenant_id"]},
        "tenant": {"id": actor["tenant_id"], "name": actor["tenant_name"], "timezone": actor["timezone"]},
        "courses": [dict(row) for row in courses],
        "stats": {"total": counts["total"] or 0, "active": counts["active"] or 0, "revoked": counts["revoked"] or 0},
    }


@app.get("/api/certificates")
def list_certificates(
    q: str = "",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    sort: str = "issued_at",
    order: str = "desc",
    actor: dict = Depends(require_actor),
    conn: sqlite3.Connection = Depends(get_connection),
) -> dict:
    base_sql, params = certificate_query(actor["tenant_id"], q, sort, order)
    count_sql = "SELECT COUNT(*) FROM (" + base_sql.split(" ORDER BY ")[0] + ")"
    total = conn.execute(count_sql, params).fetchone()[0]
    rows = conn.execute(base_sql + " LIMIT ? OFFSET ?", [*params, page_size, (page - 1) * page_size]).fetchall()
    return {
        "items": [serialize_certificate(row, actor["timezone"]) for row in rows],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
        "sort": sort,
        "order": order.lower(),
    }


@app.get("/api/certificates/export.csv")
def export_certificates(
    q: str = "",
    sort: str = "issued_at",
    order: str = "desc",
    actor: dict = Depends(require_actor),
) -> StreamingResponse:
    sql, params = certificate_query(actor["tenant_id"], q, sort, order)

    def generate() -> Iterator[str]:
        conn = connect()
        try:
            cursor = conn.execute(sql, params)
            buffer = io.StringIO()
            writer = csv.writer(buffer)
            writer.writerow(["learner_name", "course_title", "serial_number", "tenant_local_issue_date"])
            yield "\ufeff" + buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
            while True:
                rows = cursor.fetchmany(2000)
                if not rows:
                    break
                for row in rows:
                    writer.writerow([row["learner_name"], row["course_title"], row["serial"], local_date(row["issued_at"], actor["timezone"])])
                yield buffer.getvalue()
                buffer.seek(0)
                buffer.truncate(0)
        finally:
            conn.close()

    filename = f"certificates-{actor['tenant_id']}.csv"
    return StreamingResponse(
        generate(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@app.get("/api/certificates/{certificate_id}")
def get_certificate(
    certificate_id: int,
    actor: dict = Depends(require_actor),
    conn: sqlite3.Connection = Depends(get_connection),
) -> dict:
    row = conn.execute(
        """SELECT c.*, l.name AS learner_name, co.title AS course_title
           FROM certificates c JOIN learners l ON l.id = c.learner_id
           JOIN courses co ON co.id = c.course_id
           WHERE c.id = ? AND c.tenant_id = ? AND l.tenant_id = ? AND co.tenant_id = ?""",
        (certificate_id, actor["tenant_id"], actor["tenant_id"], actor["tenant_id"]),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Certificate not found")
    item = serialize_certificate(row, actor["timezone"])
    item["audit_events"] = [dict(r) for r in conn.execute(
        "SELECT action, actor_email, occurred_at, details FROM audit_events WHERE tenant_id = ? AND certificate_id = ? ORDER BY id",
        (actor["tenant_id"], certificate_id),
    ).fetchall()]
    return item


@app.post("/api/certificates/bulk-issue")
def bulk_issue(
    payload: BulkIssueRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    actor: dict = Depends(require_actor),
) -> dict:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required")
    conn = connect()
    tenant_id = actor["tenant_id"]
    request_hash = hashlib.sha256(json.dumps(payload.model_dump(), sort_keys=True).encode()).hexdigest()
    try:
        # BEGIN IMMEDIATE serializes competing writers. A concurrent retry waits, then reads
        # the first request's committed idempotency record instead of issuing again.
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT request_hash, response_json FROM idempotency_records WHERE tenant_id = ? AND idempotency_key = ?",
            (tenant_id, idempotency_key),
        ).fetchone()
        if existing:
            if existing["request_hash"] != request_hash:
                conn.rollback()
                raise HTTPException(status_code=409, detail="Idempotency key was already used with a different request")
            response_data = json.loads(existing["response_json"])
            conn.commit()
            return response_data

        course = conn.execute(
            "SELECT id, title FROM courses WHERE id = ? AND tenant_id = ?", (payload.course_id, tenant_id)
        ).fetchone()
        if course is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Course not found")

        operation_id = str(uuid.uuid4())
        outcomes: list[dict] = []
        enrollments = conn.execute(
            """SELECT e.id AS enrollment_id, e.status AS enrollment_status, l.id AS learner_id, l.name AS learner_name,
                      c.id AS existing_certificate_id
               FROM enrollments e JOIN learners l ON l.id = e.learner_id
               LEFT JOIN certificates c ON c.enrollment_id = e.id AND c.tenant_id = e.tenant_id
               WHERE e.tenant_id = ? AND e.course_id = ? ORDER BY e.id""",
            (tenant_id, payload.course_id),
        ).fetchall()
        issued_count = skipped_count = failed_count = 0
        for enrollment in enrollments:
            if enrollment["enrollment_status"] != "completed":
                outcomes.append({"learner": enrollment["learner_name"], "status": "skipped", "reason": "Enrollment is incomplete"})
                skipped_count += 1
                continue
            if enrollment["existing_certificate_id"] is not None:
                outcomes.append({"learner": enrollment["learner_name"], "status": "skipped", "reason": "Certificate already exists"})
                skipped_count += 1
                continue
            try:
                issued_at = utc_now()
                serial = f"{tenant_id.upper()}-{uuid.uuid4().hex[:12].upper()}"
                cert_id = conn.execute(
                    """INSERT INTO certificates
                       (tenant_id, enrollment_id, learner_id, course_id, serial, issued_at, issued_local_date, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'active')""",
                    (tenant_id, enrollment["enrollment_id"], enrollment["learner_id"], payload.course_id,
                     serial, issued_at, local_date(issued_at, actor["timezone"])),
                ).lastrowid
                conn.execute(
                    "INSERT INTO audit_events(tenant_id, certificate_id, actor_email, action, occurred_at, details) VALUES (?, ?, ?, 'ISSUED', ?, ?)",
                    (tenant_id, cert_id, actor["email"], issued_at, json.dumps({"operation_id": operation_id})),
                )
                outcomes.append({"learner": enrollment["learner_name"], "status": "issued", "serial": serial})
                issued_count += 1
            except sqlite3.IntegrityError as exc:
                outcomes.append({"learner": enrollment["learner_name"], "status": "failed", "reason": str(exc)})
                failed_count += 1

        response_data = {
            "operation_id": operation_id,
            "course": course["title"],
            "summary": {"issued": issued_count, "skipped": skipped_count, "failed": failed_count},
            "outcomes": outcomes,
        }
        conn.execute(
            """INSERT INTO idempotency_records(tenant_id, idempotency_key, request_hash, response_json, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            (tenant_id, idempotency_key, request_hash, json.dumps(response_data), utc_now()),
        )
        conn.commit()
        return response_data
    except HTTPException:
        if conn.in_transaction:
            conn.rollback()
        raise
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


@app.post("/api/certificates/{certificate_id}/revoke")
def revoke_certificate(
    certificate_id: int,
    actor: dict = Depends(require_actor),
) -> dict:
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT id, status FROM certificates WHERE id = ? AND tenant_id = ?",
            (certificate_id, actor["tenant_id"]),
        ).fetchone()
        if row is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="Certificate not found")
        already_revoked = row["status"] == "revoked"
        if not already_revoked:
            now = utc_now()
            conn.execute("UPDATE certificates SET status = 'revoked' WHERE id = ? AND tenant_id = ?", (certificate_id, actor["tenant_id"]))
            conn.execute(
                "INSERT INTO audit_events(tenant_id, certificate_id, actor_email, action, occurred_at, details) VALUES (?, ?, ?, 'REVOKED', ?, '{}')",
                (actor["tenant_id"], certificate_id, actor["email"], now),
            )
        conn.commit()
        return {"certificate_id": certificate_id, "status": "revoked", "already_revoked": already_revoked}
    except HTTPException:
        if conn.in_transaction:
            conn.rollback()
        raise
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/api/audit")
def list_audit(
    certificate_id: int | None = None,
    actor: dict = Depends(require_actor),
    conn: sqlite3.Connection = Depends(get_connection),
) -> dict:
    sql = "SELECT id, certificate_id, actor_email, action, occurred_at, details FROM audit_events WHERE tenant_id = ?"
    params: list = [actor["tenant_id"]]
    if certificate_id is not None:
        sql += " AND certificate_id = ?"
        params.append(certificate_id)
    sql += " ORDER BY id DESC LIMIT 200"
    return {"items": [dict(row) for row in conn.execute(sql, params).fetchall()]}
