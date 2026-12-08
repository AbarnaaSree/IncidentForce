import os
import tempfile
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Website
from app.services.website_monitor_scheduler import (
    MonitoringScheduler,
    DEFAULT_MAX_WORKERS,
    scheduler,
)


def _make_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    engine = create_engine(f"sqlite:///{path}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return engine, Session, path


def _add_website(db, name="t", url="https://example.com", enabled=True, interval_seconds=0):
    w = Website(
        name=name,
        url=url,
        enabled=enabled,
        interval_seconds=interval_seconds,
    )
    db.add(w)
    db.commit()
    db.refresh(w)
    return w


def test_scheduler_tick_runs_enabled():
    engine, Session, path = _make_db()
    db = Session()
    w = _add_website(db, interval_seconds=0)
    calls = []
    event = threading.Event()

    def check_fn(x):
        calls.append(x.id)
        event.set()

    sched = MonitoringScheduler(check_fn=check_fn, max_workers=2, session_factory=Session)
    try:
        sched.start()
        sched.tick(db=db)
        assert event.wait(timeout=5), "check was not executed"
        assert len(calls) == 1
        assert calls[0] == w.id
    finally:
        sched.stop()
    db.close()
    engine.dispose()
    os.remove(path)


def test_disabled_not_run():
    engine, Session, path = _make_db()
    db = Session()
    _add_website(db, enabled=False, interval_seconds=0)
    calls = []
    sched = MonitoringScheduler(
        check_fn=lambda x: calls.append(x.id), max_workers=2,
        session_factory=Session,
    )
    try:
        sched.start()
        sched.tick(db=db)
        time.sleep(0.3)
        assert len(calls) == 0
    finally:
        sched.stop()
    db.close()
    engine.dispose()
    os.remove(path)


def test_interval_respected():
    engine, Session, path = _make_db()
    db = Session()
    w = _add_website(db, interval_seconds=60)

    calls = []

    def check_fn(website):
        calls.append(website.id)

    class ImmediateExecutor:
        def submit(self, fn, *args, **kwargs):
            fn(*args, **kwargs)

    sched = MonitoringScheduler(
        check_fn=check_fn,
        max_workers=2,
        session_factory=Session,
        poll_interval=60,
    )

    sched._executor = ImmediateExecutor()

    try:
        # First check should execute immediately.
        sched.tick(db=db)
        assert len(calls) == 1

        # Simulate a recently completed check.
        w.last_check_at = datetime.now()
        db.commit()

        # A recent check must not be scheduled again.
        sched.tick(db=db)

        assert len(calls) == 1, (
            f"Expected one check, got {len(calls)}"
        )

    finally:
        sched._executor = None
        db.close()
        engine.dispose()
        os.remove(path)


def test_due_check_runs_non_due_skipped():
    engine, Session, path = _make_db()
    db = Session()
    w = _add_website(db, interval_seconds=60)

    calls = []
    check_completed = threading.Event()

    def check_fn(website):
        calls.append(website.id)
        check_completed.set()

    sched = MonitoringScheduler(
        check_fn=check_fn,
        poll_interval=60,
        max_workers=2,
        session_factory=Session,
    )

    try:
        sched.start()

        # Wait for the scheduler's initial background check.
        assert check_completed.wait(timeout=3), "Initial check did not execute"

        assert len(calls) == 1

        # Simulate a recently completed check.
        w.last_check_at = datetime.now()
        db.commit()

        # A recent check must not be scheduled again.
        sched.tick(db=db)

        assert len(calls) == 1, f"Expected one check, got {len(calls)}"

    finally:
        sched.stop()
        db.close()
        engine.dispose()

    os.remove(path)


def test_no_overlap_same_website():
    engine, Session, path = _make_db()
    db = Session()
    w = _add_website(db, interval_seconds=0)
    lock_acquired = threading.Event()
    finished = threading.Event()

    def slow(x):
        lock_acquired.set()
        finished.wait(timeout=2)

    sched = MonitoringScheduler(check_fn=slow, max_workers=1, session_factory=Session)
    try:
        sched.start()
        sched.tick(db=db)
        assert lock_acquired.wait(timeout=5), "first check did not start"
        sched.tick(db=db)
        time.sleep(0.3)
        finished.set()
        time.sleep(0.3)
    finally:
        sched.stop()
    db.close()
    engine.dispose()
    os.remove(path)


def test_slow_check_does_not_block_other_websites():
    engine, Session, path = _make_db()
    db = Session()

    w1 = _add_website(db, name="slow", interval_seconds=0)
    w2 = _add_website(db, name="fast", interval_seconds=0)

    calls = []
    fast_completed = threading.Event()
    lock = threading.Lock()

    def check_fn(website):
        with lock:
            calls.append(website.id)

        if website.id == w1.id:
            time.sleep(0.5)
        else:
            fast_completed.set()

    sched = MonitoringScheduler(
        check_fn=check_fn,
        max_workers=2,
        session_factory=Session,
        poll_interval=60,
    )

    try:
        sched.start()

        assert fast_completed.wait(timeout=5), (
            "Fast website was blocked by the slow website"
        )

        deadline = time.time() + 5
        while len(calls) < 2 and time.time() < deadline:
            time.sleep(0.05)

        with lock:
            assert w1.id in calls
            assert w2.id in calls
            assert len(calls) == 2, f"Unexpected repeated checks: {calls}"

    finally:
        sched.stop()
        db.close()
        engine.dispose()

    os.remove(path)


def test_sessions_not_shared_between_threads():
    engine, Session, path = _make_db()
    db = Session()

    _add_website(db, name="a", interval_seconds=0)
    _add_website(db, name="b", interval_seconds=0)

    thread_ids = set()
    session_ids = set()
    errors = []

    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def check_fn(website):
        local_db = Session()

        try:
            found = local_db.get(Website, website.id)
            assert found is not None

            with lock:
                thread_ids.add(threading.get_ident())
                session_ids.add(id(local_db))

            barrier.wait(timeout=5)

        except Exception as exc:
            with lock:
                errors.append(exc)
        finally:
            local_db.close()

    sched = MonitoringScheduler(
        check_fn=check_fn,
        max_workers=4,
        session_factory=Session,
        poll_interval=60,
    )

    try:
        sched.start()

        deadline = time.time() + 5
        while len(thread_ids) < 2 and time.time() < deadline:
            time.sleep(0.05)

        assert not errors, f"Thread/session errors: {errors}"
        assert len(thread_ids) == 2, f"Expected 2 threads, got {thread_ids}"
        assert len(session_ids) == 2, f"Expected 2 sessions, got {session_ids}"

    finally:
        sched.stop()
        db.close()
        engine.dispose()

    os.remove(path)


def test_check_failure_does_not_kill_scheduler():
    engine, Session, path = _make_db()
    db = Session()

    _add_website(db, interval_seconds=0)

    call_count = [0]
    second_call = threading.Event()

    def flaky(website):
        call_count[0] += 1

        if call_count[0] == 1:
            raise RuntimeError("boom")

        second_call.set()

    sched = MonitoringScheduler(
        check_fn=flaky,
        max_workers=2,
        session_factory=Session,
        poll_interval=0.1,
    )

    try:
        sched.start()

        assert second_call.wait(timeout=5), (
            "Scheduler did not continue after the first failed check"
        )

        assert sched._thread.is_alive()
        assert call_count[0] >= 2

    finally:
        sched.stop()
        db.close()
        engine.dispose()

    os.remove(path)


def test_scheduler_restarts_safely():
    sched = MonitoringScheduler(max_workers=2)
    sched.start()
    sched.stop()
    sched.start()
    assert sched._thread is not None and sched._thread.is_alive()
    sched.stop()


def test_pause_resume():
    engine, Session, path = _make_db()
    db = Session()
    w = _add_website(db, interval_seconds=0)
    calls = []

    sched = MonitoringScheduler(check_fn=lambda x: calls.append(x.id), max_workers=2, session_factory=Session)
    try:
        sched.start()
        sched.pause()
        assert sched.is_paused()
        sched.tick(db=db)
        time.sleep(0.3)
        assert len(calls) == 0

        sched.resume()
        assert not sched.is_paused()
        sched.tick(db=db)
        time.sleep(0.3)
        assert len(calls) == 1
    finally:
        sched.stop()
    db.close()
    engine.dispose()
    os.remove(path)


def test_default_max_workers_positive():
    assert DEFAULT_MAX_WORKERS > 0


def test_module_singleton_is_scheduler_instance():
    assert isinstance(scheduler, MonitoringScheduler)


def test_manual_check_rejected_while_scheduled_check_running():
    engine, Session, path = _make_db()
    db = Session()
    website = _add_website(db, interval_seconds=0)

    check_started = threading.Event()
    release_check = threading.Event()
    manual_calls = []

    def scheduled_check(w):
        check_started.set()
        release_check.wait(timeout=5)

    sched = MonitoringScheduler(
        check_fn=scheduled_check,
        max_workers=2,
        session_factory=Session,
        poll_interval=60,
    )

    try:
        sched.start()
        sched.tick(db=db)

        assert check_started.wait(timeout=5)

        try:
            sched.run_manual_check(
                website,
                check_fn=lambda w: manual_calls.append(w.id),
            )
            assert False, "Manual check should have been rejected"
        except RuntimeError:
            pass

        assert manual_calls == []

    finally:
        release_check.set()
        sched.stop()
        db.close()
        engine.dispose()
        os.remove(path)


def test_scheduled_check_skipped_while_manual_check_running():
    engine, Session, path = _make_db()
    db = Session()
    website = _add_website(db, interval_seconds=0)

    calls = []
    sched = MonitoringScheduler(
        check_fn=lambda w: calls.append(w.id),
        max_workers=2,
        session_factory=Session,
        poll_interval=60,
    )

    try:
        sched.start()

        def manual_check(w):
            calls.append("manual")
            return "completed"

        lock = sched._get_lock(website.id)
        result = sched.run_manual_check(
            website,
            check_fn=manual_check,
        )

        assert result == "completed"
        assert calls == ["manual"]

        # Acquire the lock manually to simulate an ongoing manual check.
        assert lock.acquire(blocking=False)

        try:
            sched.tick(db=db)
            time.sleep(0.3)
            assert calls == ["manual"]
        finally:
            lock.release()

    finally:
        sched.stop()
        db.close()
        engine.dispose()
        os.remove(path)


def test_executor_submission_failure_releases_website_lock():
    engine, Session, path = _make_db()
    db = Session()
    website = _add_website(db, interval_seconds=0)

    class FailingExecutor:
        def submit(self, *args, **kwargs):
            raise RuntimeError("Executor is shutting down")

    sched = MonitoringScheduler(
        session_factory=Session,
    )
    sched._executor = FailingExecutor()

    try:
        sched.tick(db=db)

        lock = sched._get_lock(website.id)

        assert lock.acquire(blocking=False), (
            "Website lock was not released after submission failure"
        )
        lock.release()

    finally:
        sched._executor = None
        db.close()
        engine.dispose()
        os.remove(path)
