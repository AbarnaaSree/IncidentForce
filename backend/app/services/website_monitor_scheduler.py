"""Website monitoring scheduler for IncidentForce M5.

Runs a single background loop that checks enabled websites on their
configured intervals. Design goals:

* One short-lived SQLAlchemy session per database operation - a session is
  never held open across a network request.
* Per-website locks prevent overlapping checks for the same website.
* Bounded thread-pool concurrency so a slow website cannot block every
  other website indefinitely.
* Failures are logged, never silently swallowed.
* Clean start/stop lifecycle that waits for in-progress checks.
* Pause/resume support so M3 session state stays consistent with the
  actual monitoring state.
* A module-level singleton with a start guard prevents duplicate
  scheduler instances.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Callable, Optional

from sqlalchemy.orm import Session

from ..database import SessionLocal
from ..models import Website
from .website_monitor_service import run_health_check

logger = logging.getLogger(__name__)

# Default bound on concurrent website checks. Keeps a slow or hung check
# from starving every other website.
DEFAULT_MAX_WORKERS = 4


class MonitoringScheduler:
    def __init__(
        self,
        check_fn: Optional[Callable[[Website], None]] = None,
        poll_interval: float = 1.0,
        max_workers: int = DEFAULT_MAX_WORKERS,
        session_factory: Optional[Callable[[], Session]] = None,
    ):
        # Default check function: perform the full check (network + record +
        # incident integration) using its own short-lived session.
        self._check_fn = check_fn or run_health_check
        self._poll = poll_interval
        self._max_workers = max_workers
        self._session_factory = session_factory or SessionLocal
        self._thread: Optional[threading.Thread] = None
        self._executor: Optional[ThreadPoolExecutor] = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------------ #
    # Lifecycle                                                          #
    # ------------------------------------------------------------------ #

    def start(self) -> None:
        """Start the background monitoring loop (idempotent)."""
        if self._thread is not None and self._thread.is_alive():
            return  # prevent duplicate scheduler instances
        self._stop.clear()
        self._paused.clear()
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_workers, thread_name_prefix="website-monitor"
        )
        self._thread = threading.Thread(
            target=self._run, daemon=True, name="website-monitor-scheduler"
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the scheduler and wait for in-progress checks to finish."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=15)
            self._thread = None
        if self._executor is not None:
            # Wait for in-progress checks; do not accept new ones.
            self._executor.shutdown(wait=True)
            self._executor = None

    def pause(self) -> None:
        """Pause periodic checks without stopping the loop thread."""
        self._paused.set()

    def resume(self) -> None:
        """Resume periodic checks."""
        self._paused.clear()

    def is_paused(self) -> bool:
        return self._paused.is_set()

    # ------------------------------------------------------------------ #
    # Scheduling                                                         #
    # ------------------------------------------------------------------ #

    def _get_lock(self, website_id: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._locks.get(website_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[website_id] = lock
            return lock

    def _release_lock(self, website_id: str) -> None:
        with self._locks_guard:
            lock = self._locks.get(website_id)
            if lock is not None and lock.locked():
                lock.release()

    def run_manual_check(
        self,
        website: Website,
        check_fn: Optional[Callable[[Website], None]] = None,
    ):
        """Run a manual check using the same lock as scheduled checks."""
        lock = self._get_lock(website.id)

        if not lock.acquire(blocking=False):
            raise RuntimeError(
                f"A health check is already running for website {website.id}"
            )

        try:
            runner = check_fn or self._check_fn
            return runner(website)
        finally:
            lock.release()


    def _due(self, website: Website) -> bool:
        if not website.enabled:
            return False
        if website.last_check_at is None:
            return True
        # Handle both naive and aware datetimes
        now = datetime.now(timezone.utc) if website.last_check_at.tzinfo else datetime.now()
        elapsed = (now - website.last_check_at).total_seconds()
        return elapsed >= website.interval_seconds

    def tick(self, db: Optional[Session] = None) -> None:
        """Scan for due websites and submit their checks to the pool.

        A short-lived session is used only to fetch the list of enabled
        websites; it is closed before any network request is made, so no
        session is held open during a check.
        """
        if self._executor is None:
            return

        own = db is None
        if own:
            db = self._session_factory()
        try:
            websites = db.query(Website).filter(Website.enabled == True).all()  # noqa: E712
        finally:
            if own:
                db.close()

        if self._paused.is_set():
            return

        for w in websites:
            if not self._due(w):
                continue
            
            lock = self._get_lock(w.id)

            if not lock.acquire(blocking=False):
                # A check for this website is already in flight.
                continue

            try:
                self._executor.submit(self._run_check, w.id)
            except RuntimeError:
                # Submission failed, so no worker will release this lock.
                self._release_lock(w.id)
                logger.exception(
                    "Failed to submit website check for %s",
                    w.id,
                )


    def _run_check(self, website_id: str) -> None:
        """Run a single website check in a worker thread.

        Phase 1: fetch the website with a short-lived session.
        Phase 2: perform the network check (no session open).
        Phase 3: persist the result and handle incidents with a fresh
        session. The lock is always released in the end.
        """
        try:
            # Phase 1: read the website (short-lived session).
            db = self._session_factory()
            try:
                w = db.get(Website, website_id)
            finally:
                db.close()

            if w is None or not w.enabled:
                return
            if not self._due(w):
                return

            # Phase 2: network check - no database session held open.
            self._check_fn(w)

        except Exception:  # noqa: BLE001
            # Log failures instead of silently swallowing them; one bad
            # website must not kill the scheduler or the worker pool.
            logger.exception("Website check failed for website %s", website_id)
        finally:
            self._release_lock(website_id)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001
                logger.exception("Scheduler tick failed")
            self._stop.wait(self._poll)


# module-level singleton
scheduler = MonitoringScheduler()
