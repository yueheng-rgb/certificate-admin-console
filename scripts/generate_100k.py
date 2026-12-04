#!/usr/bin/env python3
"""Generate 100,000 deterministic certificate rows for the A6 export scenario."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.db import connect, initialize_database, local_date  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", choices=("east", "west"), default="east")
    parser.add_argument("--count", type=int, default=100_000)
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be positive")

    initialize_database()
    conn = connect()
    try:
        tenant = conn.execute("SELECT timezone FROM tenants WHERE id = ?", (args.tenant,)).fetchone()
        course = conn.execute("SELECT id FROM courses WHERE tenant_id = ? AND title = 'Safety 101'", (args.tenant,)).fetchone()
        if not tenant or not course:
            raise SystemExit(f"Tenant {args.tenant!r} has not been seeded")
        timezone_name = tenant["timezone"]
        course_id = course["id"]
        issued_at = "2026-01-10T13:30:00Z"  # Deliberately equal sort values exercise stable tie ordering.
        issued_local_date = local_date(issued_at, timezone_name)
        start = 1
        while start <= args.count:
            end = min(start + 4_999, args.count)
            conn.execute("BEGIN IMMEDIATE")
            try:
                for index in range(start, end + 1):
                    name = f"A6 Export Learner {index:06d}"
                    serial = f"A6-{args.tenant.upper()}-{index:06d}"
                    conn.execute(
                        "INSERT OR IGNORE INTO learners(tenant_id, name) VALUES (?, ?)",
                        (args.tenant, name),
                    )
                    learner_id = conn.execute(
                        "SELECT id FROM learners WHERE tenant_id = ? AND name = ?",
                        (args.tenant, name),
                    ).fetchone()[0]
                    conn.execute(
                        "INSERT OR IGNORE INTO enrollments(tenant_id, learner_id, course_id, status) VALUES (?, ?, ?, 'completed')",
                        (args.tenant, learner_id, course_id),
                    )
                    enrollment_id = conn.execute(
                        "SELECT id FROM enrollments WHERE tenant_id = ? AND learner_id = ? AND course_id = ?",
                        (args.tenant, learner_id, course_id),
                    ).fetchone()[0]
                    conn.execute(
                        """INSERT OR IGNORE INTO certificates
                           (tenant_id, enrollment_id, learner_id, course_id, serial, issued_at, issued_local_date, status)
                           VALUES (?, ?, ?, ?, ?, ?, ?, 'active')""",
                        (args.tenant, enrollment_id, learner_id, course_id, serial, issued_at, issued_local_date),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            print(f"Prepared {end:,}/{args.count:,}")
            start = end + 1
        total = conn.execute("SELECT COUNT(*) FROM certificates WHERE tenant_id = ?", (args.tenant,)).fetchone()[0]
        print(f"Done. Tenant {args.tenant} now has {total:,} certificate rows.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
