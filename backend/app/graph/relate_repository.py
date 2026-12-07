"""Relate graph repository.

Domain-specific graph operations backed by the verified ``relate-db`` SDK.
All writes route through a single ``RelateClient`` connection, serialized by
a lock, to satisfy Relate's single-writer-per-process constraint.

Write-write conflicts (exit code 5, retryable) are retried with bounded
exponential backoff. Relate does not auto-retry conflicts.

Verified against relate-db 1.5.0 (https://relatedb.ai/docs).
"""

from __future__ import annotations

import time
from typing import Any, Iterator

from relate.exceptions import ProgrammingError

from .relate_client import RelateClient

# Exit code 5 = conflict / locked store. The Python client surfaces this as
# a ProgrammingError whose message contains "conflict" or "locked".
_RETRYABLE_EXIT_CODES = (5,)
_MAX_RETRIES = 3
_BACKOFF_BASE = 0.2  # seconds


def _is_retryable_error(error: Exception) -> bool:
    """Return True if the error is a retryable Relate write-write conflict."""
    msg = str(error).lower()
    return any(token in msg for token in ("conflict", "locked", "storage locked"))


class RelateRepository:
    """Graph memory repository for IncidentForce.

    Wraps ``RelateClient`` with Cypher-typed methods for node/edge creation
    and traversal. All mutating operations are idempotent where possible
    (using ``MERGE``) and retryable on write-write conflict.
    """

    def __init__(self, client: RelateClient) -> None:
        self._client = client

    # ------------------------------------------------------------------
    # Low-level execute with retry
    # ------------------------------------------------------------------

    def _execute_with_retry(
        self, cypher: str, parameters: dict[str, Any]
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(_MAX_RETRIES + 1):
            try:
                return self._client.execute(cypher, parameters)
            except ProgrammingError as exc:
                last_error = exc
                if not _is_retryable_error(exc) or attempt == _MAX_RETRIES:
                    raise
                sleep_for = _BACKOFF_BASE * (2 ** attempt)
                time.sleep(sleep_for)
        assert last_error is not None
        raise last_error

    # ------------------------------------------------------------------
    # Node operations
    # ------------------------------------------------------------------

    def create_node(self, label: str, properties: dict[str, Any]) -> Any:
        """Create a node with the given label and properties."""
        props_param = ", ".join(f"{k}: ${k}" for k in properties)
        cypher = f"CREATE (n:{label} {{{props_param}}}) RETURN n"
        return self._execute_with_retry(cypher, properties)

    def merge_node(
        self, label: str, key_property: str, properties: dict[str, Any]
    ) -> Any:
        """Idempotently create or match a node by its key property."""
        props_set = ", ".join(f"n.{k} = ${k}" for k in properties if k != key_property)
        props_create = ", ".join(f"{k}: ${k}" for k in properties)
        cypher = (
            f"MERGE (n:{label} {{{key_property}: ${key_property}}}) "
            f"ON CREATE SET n = {{{props_create}}} "
            f"ON MATCH SET {props_set} "
            f"RETURN n"
        )
        return self._execute_with_retry(cypher, properties)

    # ------------------------------------------------------------------
    # Edge / relationship operations
    # ------------------------------------------------------------------

    def create_edge(
        self,
        source_label: str,
        source_key: str,
        source_value: Any,
        edge_type: str,
        target_label: str,
        target_key: str,
        target_value: Any,
        properties: dict[str, Any] | None = None,
    ) -> Any:
        """Create a directed, typed relationship between two nodes."""
        props_param = ", ".join(f"{k}: ${k}" for k in (properties or {}))
        edge_props = f" {{{props_param}}}" if props_param else ""
        cypher = (
            f"MATCH (a:{source_label} {{{source_key}: $source_value}}), "
            f"(b:{target_label} {{{target_key}: $target_value}}) "
            f"CREATE (a)-[r:{edge_type}{edge_props}]->(b) RETURN r"
        )
        params: dict[str, Any] = {
            "source_value": source_value,
            "target_value": target_value,
        }
        params.update(properties or {})
        return self._execute_with_retry(cypher, params)

    # ------------------------------------------------------------------
    # Query / traversal
    # ------------------------------------------------------------------

    def query(self, cypher: str, parameters: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        """Execute a read-only Cypher query and return rows as dicts."""
        result = self._client.execute(cypher, parameters or {})
        return iter(result)

    def query_list(self, cypher: str, parameters: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Execute a read-only Cypher query and return all rows as a list."""
        return list(self.query(cypher, parameters))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close(self) -> None:
        self._client.close()
