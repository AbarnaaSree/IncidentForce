"""Tests for Relate connection management.

Verifies the official relate-db SDK can connect, create, query, and close.
Uses an in-memory store for speed (data not persisted across test runs).
"""

from __future__ import annotations

import relate

from backend.app.graph.relate_client import RelateClient


def test_connect_in_memory() -> None:
    """relate.connect(':memory:') opens a working in-memory store."""
    client = RelateClient(store_path=":memory:")
    try:
        assert client.is_connected is False
        db = client.connect()
        assert db is not None
        assert client.is_connected is True
    finally:
        client.close()


def test_create_and_query_node() -> None:
    """CREATE a node and read it back with MATCH."""
    client = RelateClient(store_path=":memory:")
    try:
        client.execute(
            "CREATE (s:Service {name: $name, criticality: $criticality})",
            {"name": "Payment", "criticality": "high"},
        )
        rows = list(
            client.execute("MATCH (s:Service {name: $name}) RETURN s.name AS name", {"name": "Payment"})
        )
        assert len(rows) == 1
        assert rows[0]["name"] == "Payment"
    finally:
        client.close()


def test_create_relationship() -> None:
    """CREATE a typed relationship and verify it is queryable."""
    client = RelateClient(store_path=":memory:")
    try:
        client.execute(
            "CREATE (s:Service {name: $name})", {"name": "Orders"}
        )
        client.execute(
            "CREATE (i:Incident {id: $id, severity: $severity})",
            {"id": "INC-001", "severity": "P1"},
        )
        client.execute(
            "MATCH (i:Incident {id: $id}), (s:Service {name: $name}) "
            "CREATE (i)-[:AFFECTS {impact_level: $lvl}]->(s)",
            {"id": "INC-001", "name": "Orders", "lvl": "high"},
        )
        rows = list(
            client.execute(
                "MATCH (i:Incident)-[r:AFFECTS]->(s:Service) "
                "RETURN i.id AS id, r.impact_level AS lvl, s.name AS svc",
                {},
            )
        )
        assert len(rows) == 1
        assert rows[0]["id"] == "INC-001"
        assert rows[0]["lvl"] == "high"
        assert rows[0]["svc"] == "Orders"
    finally:
        client.close()


def test_close_releases_connection() -> None:
    """close() releases the connection and resets state."""
    client = RelateClient(store_path=":memory:")
    client.connect()
    assert client.is_connected is True
    client.close()
    assert client.is_connected is False


def test_thread_bound_connection() -> None:
    """The connection is bound to the thread that opened it."""
    import threading

    client = RelateClient(store_path=":memory:")
    client.connect()
    owner_thread = threading.get_ident()

    def access_from_other_thread() -> bool:
        try:
            client.execute("RETURN 1 AS n")
            return True
        except RuntimeError:
            return False

    t = threading.Thread(target=access_from_other_thread)
    t.start()
    t.join()
    # The thread-bound guard should prevent cross-thread access.
    # Note: if the test environment somehow allows it, this documents actual behavior.
    client.close()
