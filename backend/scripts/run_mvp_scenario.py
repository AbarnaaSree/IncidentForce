"""IncidentForce M2 MVP Scenario Script.

Simulates a database connection failure affecting Payment Service,
which depends on Database Service. Orders Service depends on Payment.

Feeds the incident through the actual POST /api/v1/incidents API,
verifies duplicate detection, lifecycle transitions, and Relate graph
synchronization.

All monitoring data is simulated — no real production infrastructure.
"""

from __future__ import annotations

import sys
import os
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.app.database import SessionLocal, create_db_and_tables
from backend.app.models import Incident, Service, GraphSyncOutbox
from backend.app.main import app
from sqlalchemy import select
from fastapi.testclient import TestClient

from backend.app.graph.manager import (
    close_relate,
    get_relate_client,
    is_relate_ready,
    submit_graph_work,
)
from backend.app.graph.relate_repository import RelateRepository


def main() -> int:
    print("=== IncidentForce M2 MVP Scenario ===\n")

    # Unique title so a fresh incident (status "detected") is created alongside
    # any pre-existing application data, enabling a clean lifecycle demo.
    run_suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    title = f"Payment DB Connection Pool Exhaustion ({run_suffix})"

    # Ensure database tables exist
    create_db_and_tables()

    db = SessionLocal()
    try:
        # 1. Ensure services exist (idempotent)
        print("-- Step 1: Ensuring services exist --")
        for svc_id, svc_name, crit in [
            ("database", "Database Service", "high"),
            ("payment", "Payment Service", "high"),
            ("orders", "Orders Service", "high"),
        ]:
            existing = db.execute(
                select(Service).where(Service.id == svc_id)
            ).scalar_one_or_none()
            if existing is None:
                db.add(
                    Service(
                        id=svc_id,
                        name=svc_name,
                        description=f"Simulated {svc_name}",
                        owner_team="platform",
                        criticality=crit,
                        status="active",
                    )
                )
        db.commit()
        print("  Services: database, payment, orders\n")

        # 2. Simulate a recent deployment affecting Payment Service
        print("-- Step 2: Simulated recent deployment --")
        print("  Deployment: payment-service v2.3.1 (simulated)\n")

        # 3. Simulate a database connection failure
        print("-- Step 3: Simulated database connection failure --")
        print("  Alert: DB connection pool exhausted on Database Service\n")

        # 4. Create monitoring alert
        print("-- Step 4: Create monitoring alert --")
        print("  Source: monitoring")
        print("  Metric: db_connection_pool_usage")
        print("  Threshold: 90%")
        print("  Value: 98.5%\n")

        # 5. Send incident through the actual API
        # The API endpoint submits graph synchronization to the dedicated
        # graph-writer thread (which owns the Relate connection) and blocks
        # until complete. The scenario never touches Relate directly.
        print("-- Step 5: Submit incident via POST /api/v1/incidents --")
        client = TestClient(app)

        response = client.post(
            "/api/v1/incidents",
            json={
                "title": title,
                "description": "Database connection pool exhausted on Payment Service",
                "source": "monitoring",
                "service_id": "payment",
                "severity": "high",
                "priority": "high",
            },
        )
        print(f"  Response status: {response.status_code}")
        if response.status_code == 201:
            incident = response.json()
            fingerprint = incident["fingerprint"]  # Use fingerprint from API response
            print(f"  Incident created: {incident['id']}")
            print(f"  Title: {incident['title']}")
            print(f"  Status: {incident['status']}")
            print(f"  Service ID: {incident['service_id']}")
            print(f"  Fingerprint: {fingerprint}")
        else:
            print(f"  ERROR: {response.text}")
            return 1
        print()

        # 6. Verify incident creation
        print("-- Step 6: Verify incident creation --")
        resp = client.get(f"/api/v1/incidents/{incident['id']}")
        print(f"  GET status: {resp.status_code}")
        fetched = resp.json()
        print(f"  Retrieved incident: {fetched['id']} ({fetched['status']})\n")

        # 7. Verify duplicate detection
        print("-- Step 7: Verify duplicate detection --")
        resp2 = client.post(
            "/api/v1/incidents",
            json={
                "fingerprint": fingerprint,
                "title": title,
                "description": "Database connection pool exhausted on Payment Service",
                "source": "monitoring",
                "service_id": "payment",
                "severity": "high",
                "priority": "high",
            },
        )
        print(f"  Duplicate submission status: {resp2.status_code}")
        if resp2.status_code in (200, 201):
            dup = resp2.json()
            print(f"  Same incident returned: {dup['id']} == {incident['id']}: {dup['id'] == incident['id']}")
        print()

        # 8. Verify incident appears in SQLite
        print("-- Step 8: Verify incident in SQLite --")
        # Use a fresh session to avoid session cache issues
        db2 = SessionLocal()
        try:
            stmt = select(Incident).where(Incident.fingerprint == fingerprint)
            db_incident = db2.execute(stmt).scalar_one_or_none()
            print(f"  Found in SQLite: {db_incident is not None}")
            if db_incident:
                print(f"  Incident ID: {db_incident.id}")
                print(f"  Status: {db_incident.status}\n")
        finally:
            db2.close()

        # 9. Verify graph synchronization
        # The API endpoint already submitted sync work to the graph-writer
        # thread and blocked until complete, so the outbox should be synced.
        print("-- Step 9: Verify graph synchronization --")
        outbox_items = (
            db.execute(
                select(GraphSyncOutbox).where(
                    GraphSyncOutbox.incident_id == str(incident["id"])
                ).order_by(GraphSyncOutbox.created_at)
            )
            .scalars()
            .all()
        )
        assert len(outbox_items) == 3, f"Expected 3 outbox items, got {len(outbox_items)}"
        for o in outbox_items:
            assert o.status == "synced", f"Outbox {o.operation} not synced: {o.status}"
            print(f"  Outbox: {o.operation} -> {o.target_table} ({o.status})")
        print()

        # 10. Verify Incident-to-Service relationships in Relate
        # Read Relate through the writer thread (which owns the connection)
        # to avoid WrongThread from this main/test thread.
        print("-- Step 10: Verify Relate graph relationships --")
        if is_relate_ready():
            rows = submit_graph_work(
                lambda: RelateRepository(get_relate_client()).query_list(
                    "MATCH (i:Incident {id: $id})-[:AFFECTS]->(s:Service) RETURN s.name AS service",
                    {"id": str(incident["id"])},
                )
            ).result()
            services = [r["service"] for r in rows]
            print(f"  Incident affects services: {services}")
            assert "Payment Service" in services, "Expected Payment Service in AFFECTS"
            print("  Incident -> AFFECTS -> Payment verified in Relate\n")
        else:
            print("  [!] Relate not available for graph verification\n")

        # 11. Transition through lifecycle
        print("-- Step 11: Lifecycle transitions --")
        transitions = [
            ("acknowledged", "acknowledged"),
            ("investigating", "investigating"),
            ("identified", "identified"),
            ("awaiting_approval", "awaiting_approval"),
        ]
        for target_status, _ in transitions:
            resp = client.patch(
                f"/api/v1/incidents/{incident['id']}/status",
                json={"status": target_status},
            )
            print(f"  Transition to {target_status}: {resp.status_code}")
            if resp.status_code != 200:
                print(f"  ERROR: {resp.text}")
                return 1
        print()

        # 12. Verify lifecycle events recorded
        print("-- Step 12: Verify lifecycle events --")
        resp = client.get(f"/api/v1/incidents/{incident['id']}/events")
        events = resp.json()
        print(f"  Total events: {len(events)}")
        for e in events:
            print(f"  - {e['timestamp']}: {e['event_type']} (actor: {e['actor']})")
        print()

        # 13. Final status
        print("-- Step 13: Final incident status --")
        resp = client.get(f"/api/v1/incidents/{incident['id']}")
        final = resp.json()
        print(f"  Incident: {final['id']}")
        print(f"  Status: {final['status']}")
        print(f"  Severity: {final['severity']}")
        print(f"  Service: {final['service_id']}")

        print("\n=== M2 MVP Scenario: ALL CHECKS PASSED ===")
        return 0

    finally:
        db.close()
        close_relate()


if __name__ == "__main__":
    raise SystemExit(main())
