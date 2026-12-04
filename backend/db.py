from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "app.db"


def get_db_path() -> str:
    return os.getenv("DB_PATH", str(DEFAULT_DB_PATH))


def connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    if path != ":memory:":
        current_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        if str(current_mode).lower() != "wal":
            conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
    return conn


def local_date(utc_iso: str, timezone_name: str) -> str:
    dt = datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    return dt.astimezone(ZoneInfo(timezone_name)).date().isoformat()


def initialize_database(db_path: str | None = None) -> None:
    conn = connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tenants (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                timezone TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS admins (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE,
                token TEXT NOT NULL UNIQUE,
                tenant_id TEXT NOT NULL REFERENCES tenants(id)
            );
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                title TEXT NOT NULL,
                UNIQUE(tenant_id, title)
            );
            CREATE TABLE IF NOT EXISTS learners (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS enrollments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                learner_id INTEGER NOT NULL REFERENCES learners(id),
                course_id INTEGER NOT NULL REFERENCES courses(id),
                status TEXT NOT NULL CHECK(status IN ('completed', 'incomplete')),
                UNIQUE(tenant_id, learner_id, course_id)
            );
            CREATE TABLE IF NOT EXISTS certificates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                enrollment_id INTEGER NOT NULL UNIQUE REFERENCES enrollments(id),
                learner_id INTEGER NOT NULL REFERENCES learners(id),
                course_id INTEGER NOT NULL REFERENCES courses(id),
                serial TEXT NOT NULL UNIQUE,
                issued_at TEXT NOT NULL,
                issued_local_date TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('active', 'revoked')) DEFAULT 'active'
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                certificate_id INTEGER NOT NULL REFERENCES certificates(id),
                actor_email TEXT NOT NULL,
                action TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS idempotency_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL REFERENCES tenants(id),
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(tenant_id, idempotency_key)
            );
            CREATE INDEX IF NOT EXISTS idx_cert_tenant_date ON certificates(tenant_id, issued_local_date, id);
            CREATE INDEX IF NOT EXISTS idx_cert_tenant_serial ON certificates(tenant_id, serial);
            CREATE INDEX IF NOT EXISTS idx_learner_tenant_name ON learners(tenant_id, name);
            CREATE INDEX IF NOT EXISTS idx_enrollments_tenant_course ON enrollments(tenant_id, course_id, status);
            CREATE INDEX IF NOT EXISTS idx_audit_tenant_cert ON audit_events(tenant_id, certificate_id);
            """
        )
        seed_demo_data(conn)
    finally:
        conn.close()


def seed_demo_data(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) FROM tenants").fetchone()[0] > 0:
        return

    tenants = [
        ("east", "Tenant East", "Australia/Sydney"),
        ("west", "Tenant West", "Australia/Perth"),
    ]
    conn.executemany("INSERT INTO tenants(id, name, timezone) VALUES (?, ?, ?)", tenants)

    for tenant_id, email, token, tz in [
        ("east", "alice@east.test", "alice-east-token", "Australia/Sydney"),
        ("west", "bob@west.test", "bob-west-token", "Australia/Perth"),
    ]:
        conn.execute("INSERT INTO admins(email, token, tenant_id) VALUES (?, ?, ?)", (email, token, tenant_id))
        course_id = conn.execute(
            "INSERT INTO courses(tenant_id, title) VALUES (?, ?)", (tenant_id, "Safety 101")
        ).lastrowid
        learner_ids: dict[str, int] = {}
        for learner_name in ("Alex Lee", "Priya Shah", "Sam Taylor"):
            learner_ids[learner_name] = conn.execute(
                "INSERT INTO learners(tenant_id, name) VALUES (?, ?)", (tenant_id, learner_name)
            ).lastrowid
        alex_enrollment = conn.execute(
            "INSERT INTO enrollments(tenant_id, learner_id, course_id, status) VALUES (?, ?, ?, 'completed')",
            (tenant_id, learner_ids["Alex Lee"], course_id),
        ).lastrowid
        conn.execute(
            "INSERT INTO enrollments(tenant_id, learner_id, course_id, status) VALUES (?, ?, ?, 'completed')",
            (tenant_id, learner_ids["Priya Shah"], course_id),
        )
        conn.execute(
            "INSERT INTO enrollments(tenant_id, learner_id, course_id, status) VALUES (?, ?, ?, 'incomplete')",
            (tenant_id, learner_ids["Sam Taylor"], course_id),
        )
        issued_at = "2026-01-10T13:30:00Z"
        serial = f"{tenant_id.upper()}-DEMO-000001"
        cert_id = conn.execute(
            """INSERT INTO certificates
               (tenant_id, enrollment_id, learner_id, course_id, serial, issued_at, issued_local_date, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'active')""",
            (tenant_id, alex_enrollment, learner_ids["Alex Lee"], course_id, serial, issued_at, local_date(issued_at, tz)),
        ).lastrowid
        conn.execute(
            "INSERT INTO audit_events(tenant_id, certificate_id, actor_email, action, occurred_at, details) VALUES (?, ?, ?, 'ISSUED', ?, '{}')",
            (tenant_id, cert_id, email, issued_at),
        )
