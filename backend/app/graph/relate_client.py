"""Relate graph database client.

Manages a single, thread-bound ``relate.connect()`` connection owned by the
FastAPI event-loop thread. All graph writes route through this client so the
Relate single-writer-per-process constraint is never violated.

Verified against relate-db 1.5.0 (https://relatedb.ai/docs).
"""

from __future__ import annotations

import threading
from typing import Any, Optional

import relate
from relate.connection import Database


class RelateClient:
    """Singleton-style wrapper around a single Relate database connection.

    The Python ``relate`` client binds a connection to the thread that opened
    it; using it from another thread raises ``WrongThread``. This class pins
    the connection to the creating thread and serializes all access through a
    lock so concurrent asyncio tasks never conflict.
    """

    def __init__(self, store_path: str = "./data/incidentforce.rl") -> None:
        self._store_path = store_path
        self._db: Optional[Database] = None
        self._owner_thread: Optional[int] = None
        self._lock = threading.RLock()

    # Internal ------------------------------------------------------------

    def _ensure_owner_thread(self) -> None:
        current = threading.get_ident()
        if self._owner_thread is None:
            self._owner_thread = current
        elif self._owner_thread != current:
            raise RuntimeError(
                f"RelateClient connection is thread-bound: opened on thread "
                f"{self._owner_thread}, accessed from {current}."
            )

    def _ensure_connected(self) -> None:
        self._ensure_owner_thread()
        if self._db is None:
            self._db = relate.connect(self._store_path)

    # Public API ----------------------------------------------------------

    def connect(self) -> Database:
        """Open (or return) the persistent Relate connection."""
        with self._lock:
            self._ensure_connected()
            assert self._db is not None
            return self._db

    def execute(self, cypher: str, parameters: dict[str, Any] | None = None) -> Any:
        """Execute a Cypher statement against the persistent store."""
        with self._lock:
            db = self.connect()
            return db.execute(cypher, parameters or {})

    def close(self) -> None:
        """Close the Relate connection and release the store lock."""
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
                self._owner_thread = None

    @property
    def store_path(self) -> str:
        return self._store_path

    @property
    def is_connected(self) -> bool:
        return self._db is not None
