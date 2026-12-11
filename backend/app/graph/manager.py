"""Graph connection manager for IncidentForce.

M2: Dedicated graph-writer thread owns the single Relate connection.

Architecture
------------
- The Relate connection is created, used, and closed *exclusively* on a single
  background graph-writer thread. RelateClient is thread-bound (M1 design), so
  this guarantees no WrongThread errors.
- API route handlers run in Starlette's thread pool. They must never touch
  Relate directly. Instead they submit graph-sync work items to a serialized
  queue and block on a Future until the writer thread completes the work.
- The single writer thread serializes all graph writes, satisfying Relate's
  single-writer-per-process constraint.

Connection failure handling
---------------------------
- If RelateClient.connect() fails on the writer thread, the error is captured
  in ``_writer_error`` and every pending/queued Future is failed with it so
  callers are never left hanging.
- ``submit_graph_work()`` fails a Future immediately if the writer previously
  failed to start.

Shutdown
--------
- ``close_relate()`` sends a sentinel to the queue, waits for the writer thread
  to finish draining already-queued work, then clears shared state. The Relate
  connection is closed *only* by the writer thread (inside its finally block).
- Futures still pending after shutdown are failed rather than silently
  abandoned.

GraphSyncOutbox design
----------------------
SQLite + GraphSyncOutbox is unchanged: the API thread commits the incident and
pending outbox records, then submits the sync work to the writer. The writer
thread performs the Relate writes and updates the outbox statuses in its own
SQLite transaction.
"""

from __future__ import annotations

import os
import queue
import threading
from concurrent.futures import Future
from typing import Any, Callable, Optional

from .relate_client import RelateClient

# ---------------------------------------------------------------------------
# Writer state
# ---------------------------------------------------------------------------

_writer_thread: Optional[threading.Thread] = None
_work_queue: Optional["queue.Queue[Any]"] = None
_stop_event: Optional[threading.Event] = None
_relate_client: Optional[RelateClient] = None
_writer_ready = False
_writer_error: Optional[BaseException] = None


def _configured_store_path() -> str:
    """Resolve documented Relate path, preserving the M9 override alias."""
    return (
        os.getenv("INCIDENTFORCE_RELATE_STORE")
        or os.getenv("RELATE_STORE_PATH")
        or "./data/incidentforce.rl"
    )
_init_lock = threading.RLock()
_writer_lock = threading.Lock()

_SENTINEL: Any = object()


def _drain_and_fail_queue() -> None:
    """Fail every Future still waiting in the work queue.

    Called when the writer fails to start or is shutting down, so pending
    Futures receive an error instead of blocking forever.
    """
    if _work_queue is None:
        return
    drained = []
    while True:
        try:
            item = _work_queue.get_nowait()
        except queue.Empty:
            break
        drained.append(item)
    for item in drained:
        if item is _SENTINEL:
            continue
        fn, future = item
        if not future.cancelled():
            future.set_exception(
                RuntimeError("Graph writer unavailable: Relate connection failed or writer shut down")
            )


def _writer_loop() -> None:
    """Background thread: owns the Relate connection and executes queued work.

    The RelateClient is created and connected on this thread and is never
    accessed from any other thread.
    """
    global _relate_client, _writer_ready, _writer_error

    client = _relate_client
    if client is None:
        # Read at writer-start time so tests/deployments can override the path.
        store_path = _configured_store_path()
        client = RelateClient(store_path=store_path)
        _relate_client = client

    # Connection failures are surfaced to callers via _writer_error and by
    # failing every pending Future. Relate is never left in a half-ready state.
    try:
        client.connect()  # bind the connection to THIS (writer) thread
    except Exception as exc:  # noqa: BLE001
        _writer_error = exc
        _writer_ready = False
        _drain_and_fail_queue()
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass
        _relate_client = None
        return

    _writer_ready = True

    try:
        q = _work_queue
        while True:
            item = q.get()  # blocks until work arrives or shutdown
            if item is _SENTINEL:
                break
            fn, future = item
            try:
                result = fn()
                if not future.cancelled():
                    future.set_result(result)
            except Exception as exc:  # noqa: BLE001
                if not future.cancelled():
                    future.set_exception(exc)
    finally:
        # The Relate connection is closed exclusively by this writer thread.
        try:
            client.close()
        except Exception:  # noqa: BLE001
            pass
        _relate_client = None
        _writer_ready = False


def start_graph_writer() -> None:
    """Start the graph-writer thread (idempotent). Connects Relate on it."""
    global _writer_thread, _work_queue, _stop_event, _writer_error
    with _init_lock:
        if _writer_thread is not None and _writer_thread.is_alive():
            return
        _writer_error = None
        _work_queue = queue.Queue()
        _stop_event = threading.Event()
        _writer_thread = threading.Thread(target=_writer_loop, name="graph-writer", daemon=True)
        _writer_thread.start()


def ensure_relate_connected() -> None:
    """Start the graph writer so Relate is available on the writer thread.

    Kept for API compatibility; callers should use submit_graph_work() to
    perform graph writes rather than accessing Relate directly.
    """
    start_graph_writer()


def submit_graph_work(fn: Callable[[], Any]) -> Future:
    """Submit a unit of graph-sync work to the writer thread.

    The callable runs on the writer thread, where the Relate connection is
    owned. Returns a Future whose result is the callable's return value (or
    raised exception). Callers that need to block use future.result().

    If the writer previously failed to start, the returned Future fails
    immediately rather than blocking forever.
    """
    global _work_queue, _writer_thread
    with _init_lock:
        if _writer_error is not None:
            future: Future = Future()
            future.set_exception(
                RuntimeError(f"Graph writer failed to start: {_writer_error}")
            )
            return future
        if _work_queue is None or _writer_thread is None or not _writer_thread.is_alive():
            start_graph_writer()
        future = Future()
        _work_queue.put((fn, future))  # type: ignore[arg-type]
        return future


def is_relate_ready() -> bool:
    """Return True if the writer thread has been started and Relate connected."""
    return _writer_ready


def get_writer_thread_id() -> Optional[int]:
    """Return the thread ID that owns the Relate connection (the writer)."""
    if _writer_thread is None:
        return None
    return _writer_thread.ident


def get_graph_writer_lock() -> threading.Lock:
    """Return the lock used to serialize graph-writer lifecycle.

    Actual graph-write serialization is provided by the single writer thread;
    this lock guards writer start/stop and is kept for API compatibility.
    """
    return _writer_lock


def get_relate_client() -> Optional[RelateClient]:
    """Return the RelateClient owned by the writer thread.

    Only the writer thread should call connect()/execute()/close() on it.
    Other threads may use it only through submit_graph_work().
    """
    return _relate_client


def close_relate() -> None:
    """Stop the graph-writer thread and close the Relate connection.

    The Relate connection is closed exclusively by the writer thread (inside
    its finally block). This function signals shutdown via a sentinel, waits
    for the writer to finish draining pending work, then clears shared state.
    Any Futures still pending after shutdown are failed rather than abandoned.

    If the writer thread does not terminate within the shutdown timeout,
    global state is preserved so shutdown can be retried safely; a
    RuntimeError is raised to report the timeout.
    """
    global _writer_thread, _work_queue, _stop_event, _relate_client, _writer_ready, _writer_error

    with _init_lock:
        if _writer_thread is None:
            return

        if not _writer_thread.is_alive():
            # Writer already terminated; clean up any leftover state.
            _work_queue = None
            _stop_event = None
            _relate_client = None
            _writer_thread = None
            _writer_ready = False
            _writer_error = None
            return

        if _work_queue is not None:
            _work_queue.put(_SENTINEL)  # type: ignore[arg-type]

        # Release the lock while waiting so the writer can acquire it to
        # update shared state in its finally block.
        _init_lock.release()
        try:
            _writer_thread.join(timeout=15)
        finally:
            _init_lock.acquire()

        if _writer_thread.is_alive():
            # Writer did not terminate in time. Preserve all references so
            # the Relate connection stays owned by the live writer thread and
            # shutdown can be retried safely.
            raise RuntimeError(
                "Graph writer shutdown timed out: writer thread did not terminate "
                "within 15s. Relate connection remains owned by the writer thread. "
                "Retry close_relate() once the writer has finished pending work."
            )

        # Writer terminated successfully; drain any unprocessed futures and
        # only then clear global state.
        _drain_and_fail_queue()

        _work_queue = None
        _stop_event = None
        _relate_client = None
        _writer_thread = None
        _writer_ready = False
        _writer_error = None
