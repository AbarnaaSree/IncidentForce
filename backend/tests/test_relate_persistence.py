"""Tests for Relate persistence across close/reopen and idempotent writes.

Uses a persistent .rl store under data/. Verifies that closing and reopening
the store preserves all nodes and relationships, and that MERGE-based writes
are idempotent.
"""

from __future__ import annotations

import os
import shutil

import pytest

from backend.app.graph.relate_client import RelateClient
from backend.app.graph.relate_repository import RelateRepository

STORE_PATH = "./data/test_persistence.rl"


@pytest.fixture
def clean_store() -> str:
    """Remove any leftover store before/after the test."""
    # Clean before (handle both file and directory layouts)
    if os.path.exists(STORE_PATH):
        if os.path.isdir(STORE_PATH):
            shutil.rmtree(STORE_PATH, ignore_errors=True)
        else:
            os.remove(STORE_PATH)
    yield STORE_PATH
    # Clean after
    if os.path.exists(STORE_PATH):
        if os.path.isdir(STORE_PATH):
            shutil.rmtree(STORE_PATH, ignore_errors=True)
        else:
            os.remove(STORE_PATH)


def test_persistent_store_create_and_reopen(clean_store: str) -> None:
    """Create nodes+edges, close, reopen, verify data survives."""
    client = RelateClient(store_path=clean_store)
    repo = RelateRepository(client)
    try:
        # Create Service + Incident + Evidence
        repo.create_node("Service", {"name": "Payment", "criticality": "high"})
        repo.create_node("Incident", {"id": "INC-001", "severity": "P1"})
        repo.create_node("Evidence", {"id": "E-001", "type": "log", "content": "db timeout"})

        # Create relationships
        repo.create_edge(
            "Incident", "id", "INC-001",
            "AFFECTS",
            "Service", "name", "Payment",
            {"impact_level": "high"},
        )
        repo.create_edge(
            "Evidence", "id", "E-001",
            "SUPPORTS",
            "Incident", "id", "INC-001",
            {"support_strength": "strong"},
        )

        # Query before close
        rows_before = repo.query_list(
            "MATCH (i:Incident {id: $id})-[:AFFECTS]->(s:Service) "
            "RETURN i.id AS id, s.name AS svc",
            {"id": "INC-001"},
        )
        assert len(rows_before) == 1
        assert rows_before[0]["svc"] == "Payment"

        # Close the connection
        client.close()
        assert client.is_connected is False

        # Reopen the same store
        client2 = RelateClient(store_path=clean_store)
        repo2 = RelateRepository(client2)
        try:
            rows_after = repo2.query_list(
                "MATCH (i:Incident {id: $id})-[:AFFECTS]->(s:Service) "
                "RETURN i.id AS id, s.name AS svc",
                {"id": "INC-001"},
            )
            assert len(rows_after) == 1
            assert rows_after[0]["svc"] == "Payment"

            # Verify Evidence SUPPORTS relationship survived
            supp_rows = repo2.query_list(
                "MATCH (e:Evidence {id: $eid})-[:SUPPORTS]->(i:Incident {id: $iid}) "
                "RETURN e.id AS eid, i.id AS iid",
                {"eid": "E-001", "iid": "INC-001"},
            )
            assert len(supp_rows) == 1
        finally:
            client2.close()
    finally:
        client.close()


def test_idempotent_merge_does_not_duplicate(clean_store: str) -> None:
    """MERGE on the same key produces a single node, not duplicates."""
    client = RelateClient(store_path=clean_store)
    repo = RelateRepository(client)
    try:
        # Same fingerprint written twice
        repo.merge_node("Incident", "fingerprint", {
            "fingerprint": "pay-db-failure",
            "id": "INC-001",
            "title": "Payment DB Failure",
            "severity": "P1",
        })
        repo.merge_node("Incident", "fingerprint", {
            "fingerprint": "pay-db-failure",
            "id": "INC-001",
            "title": "Payment DB Failure",
            "severity": "P1",
        })

        count = repo.query_list(
            "MATCH (i:Incident {fingerprint: $fp}) RETURN count(i) AS c",
            {"fp": "pay-db-failure"},
        )
        assert count[0]["c"] == 1
    finally:
        client.close()
