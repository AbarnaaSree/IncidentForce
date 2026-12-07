"""Relate integration spike — end-to-end M1 demonstration.

Creates sample Service, Incident, and Evidence entities; links them with
AFFECTS and SUPPORTS relationships; queries the graph; closes and reopens
the persistent store; verifies data survives; tests idempotent MERGE writes.

Run:
    python backend/scripts/relate_spike.py
"""

from __future__ import annotations

import os
import shutil
import sys

# Ensure the backend package is importable when run as a script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.app.graph.relate_client import RelateClient
from backend.app.graph.relate_repository import RelateRepository

STORE_PATH = "./data/incidentforce.rl"


def reset_store(path: str) -> None:
    if os.path.exists(path):
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        else:
            os.remove(path)


def main() -> int:
    print("=== IncidentForce M1 Relate Spike ===")
    print(f"Store path: {STORE_PATH}\n")

    reset_store(STORE_PATH)

    client = RelateClient(store_path=STORE_PATH)
    repo = RelateRepository(client)

    try:
        # 1. Create entities
        print("-- Creating Service, Incident, Evidence nodes --")
        repo.create_node("Service", {"name": "Payment", "criticality": "high", "owner_team": "payments"})
        repo.create_node("Service", {"name": "Orders", "criticality": "high", "owner_team": "orders"})
        repo.create_node("Incident", {"id": "INC-001", "title": "Payment DB Failure", "severity": "P1", "status": "open"})
        repo.create_node("Evidence", {"id": "E-001", "type": "log", "content": "DB connection pool exhausted", "confidence": 0.9})
        print("Nodes created.\n")

        # 2. Create relationships
        print("-- Creating relationships --")
        repo.create_edge(
            "Incident", "id", "INC-001",
            "AFFECTS",
            "Service", "name", "Payment",
            {"impact_level": "high", "recorded_at": "2026-12-07T22:00:00Z"},
        )
        repo.create_edge(
            "Incident", "id", "INC-001",
            "AFFECTS",
            "Service", "name", "Orders",
            {"impact_level": "medium", "recorded_at": "2026-12-07T22:00:00Z"},
        )
        repo.create_edge(
            "Evidence", "id", "E-001",
            "SUPPORTS",
            "Incident", "id", "INC-001",
            {"support_strength": "strong", "recorded_by": "Investigation Agent"},
        )
        print("Relationships created.\n")

        # 3. Query the graph
        print("-- Cypher query: Incident AFFECTS Service --")
        rows = repo.query_list(
            "MATCH (i:Incident {id: $id})-[r:AFFECTS {impact_level: $lvl}]->(s:Service) "
            "RETURN i.id AS incident, s.name AS service, r.impact_level AS impact",
            {"id": "INC-001", "lvl": "high"},
        )
        for row in rows:
            print(f"  {row['incident']} AFFECTS {row['service']} (impact={row['impact']})")
        assert len(rows) == 1
        assert rows[0]["service"] == "Payment"
        print()

        print("-- Cypher query: Evidence SUPPORTS Incident --")
        rows = repo.query_list(
            "MATCH (e:Evidence {id: $eid})-[r:SUPPORTS]->(i:Incident {id: $iid}) "
            "RETURN e.id AS evidence, i.id AS incident, r.support_strength AS strength",
            {"eid": "E-001", "iid": "INC-001"},
        )
        for row in rows:
            print(f"  {row['evidence']} SUPPORTS {row['incident']} (strength={row['strength']})")
        assert len(rows) == 1
        print()

        # 4. Close and reopen
        print("-- Closing and reopening the persistent store --")
        client.close()
        print("Connection closed.")

        client2 = RelateClient(store_path=STORE_PATH)
        repo2 = RelateRepository(client2)
        try:
            rows = repo2.query_list(
                "MATCH (i:Incident {id: $id})-[:AFFECTS]->(s:Service) RETURN s.name AS service",
                {"id": "INC-001"},
            )
            services = [r["service"] for r in rows]
            print(f"After reopen, Incident INC-001 affects: {services}")
            assert "Payment" in services
            assert "Orders" in services

            supp = repo2.query_list(
                "MATCH (e:Evidence {id: $eid})-[:SUPPORTS]->(i:Incident {id: $iid}) RETURN e.id AS eid",
                {"eid": "E-001", "iid": "INC-001"},
            )
            assert len(supp) == 1
            print("Evidence SUPPORTS relationship survived reopen.\n")
        finally:
            client2.close()
    finally:
        client.close()

    # 5. Idempotent MERGE test
    print("-- Idempotent MERGE test --")
    reset_store(STORE_PATH)
    client3 = RelateClient(store_path=STORE_PATH)
    repo3 = RelateRepository(client3)
    try:
        repo3.merge_node("Incident", "fingerprint", {
            "fingerprint": "pay-db-failure",
            "id": "INC-002",
            "title": "Payment DB Failure",
            "severity": "P1",
        })
        repo3.merge_node("Incident", "fingerprint", {
            "fingerprint": "pay-db-failure",
            "id": "INC-002",
            "title": "Payment DB Failure",
            "severity": "P1",
        })
        count = repo3.query_list(
            "MATCH (i:Incident {fingerprint: $fp}) RETURN count(i) AS c",
            {"fp": "pay-db-failure"},
        )
        print(f"MERGE count after 2 writes: {count[0]['c']} (expected 1)")
        assert count[0]["c"] == 1
    finally:
        client3.close()

    print("\n=== M1 Relate Spike: ALL CHECKS PASSED ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
