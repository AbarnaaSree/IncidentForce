# IncidentForce — M5: Website Monitoring Agent

**Milestone:** M5 — Website Monitoring Agent  
**Project:** IncidentForce  
**Status:** Implementation and backend tests completed; final review pending  
**Date:** December 8, 2026

---

## 1. Overview

M5 introduces website monitoring capabilities to IncidentForce.

The Website Monitoring Agent periodically checks registered websites, records health-check results, tracks availability and response times, and integrates website failures with the existing incident management system.

The implementation preserves the existing IncidentForce architecture and reuses M1–M4 components.

SQLite remains the operational source of truth, while Relate provides persistent graph memory through the existing GraphSyncOutbox mechanism.

## 2. Implementation Summary

The following components were implemented or extended:

- Website management API.
- Website and WebsiteCheck database models.
- HTTP/HTTPS health-check service.
- SSRF protection and IP-pinned connections.
- Background monitoring scheduler.
- Bounded concurrent health checks.
- Website check history and status tracking.
- Incident creation, deduplication and recovery integration.
- M3 session pause/resume integration.
- M4 Agent Capability Registry integration.
- FastAPI application lifecycle integration.

## 3. Database Models

### Website

Stores registered website configuration and monitoring state.

Fields include:

- Website ID.
- Name.
- URL.
- Description.
- Enabled status.
- Monitoring interval.
- Request timeout.
- Expected HTTP status codes.
- Expected content.
- Current monitoring status.
- Last check timestamp.
- Last successful check timestamp.
- Creation and update timestamps.

### WebsiteCheck

Stores individual health-check results.

Fields include:

- Check ID.
- Website ID.
- Check timestamp.
- HTTP status code.
- Response time.
- Availability.
- Error category.
- Error message.

SQLite is used for operational persistence.

## 4. Website Management API

The implementation reports 11 website-related API endpoints.

These endpoints support website management, monitoring operations and access to monitoring results.

The exact HTTP methods, paths and request/response schemas should be verified against `backend/app/api/websites.py` before publishing an endpoint reference.

## 5. Health-Check Service

The monitoring service supports:

- HTTP and HTTPS requests.
- Expected status-code validation.
- Expected content validation.
- Response-time measurement.
- Timeout handling.
- Redirect processing.
- Error categorization.
- Persistent check history.

The service uses IP-pinned HTTP/HTTPS connections to reduce DNS rebinding and SSRF risks.

HTTPS connections retain the original hostname for TLS SNI and certificate hostname verification.

## 6. SSRF Protection

The implementation includes network destination validation.

Security controls reported by the implementation include:

- URL scheme validation.
- Localhost restrictions.
- Private IP restrictions.
- Loopback address restrictions.
- Link-local address restrictions.
- Multicast and reserved address restrictions.
- Cloud metadata address restrictions.
- DNS result validation.
- IP-pinned network connections.
- TLS hostname verification.
- Redirect destination validation.
- HTTPS downgrade protection.
- Bounded response handling.
- Network timeout handling.

Security controls implemented include URL scheme and credential validation, IPv4 and IPv6 destination filtering, DNS response validation, IP-pinned connections, TLS hostname verification, redirect destination revalidation, HTTPS downgrade prevention, redirect limits, and response size limits.

Automated regression tests cover these security controls and their relevant failure paths. These tests provide implementation-level verification; they do not constitute a third-party security audit or production penetration test.The exact test evidence should remain available in the security tests and implementation.

## 7. Monitoring Scheduler

The monitoring scheduler provides:

- Periodic website checks.
- Configurable monitoring intervals.
- Bounded thread-pool concurrency.
- Per-website locking.
- Prevention of overlapping checks.
- Independent database sessions for worker operations.
- Pause and resume support.
- Exception handling.
- Clean shutdown.
- Safe restart behavior.
- Protection against duplicate scheduler startup.

Network requests are performed without holding database sessions open.

## 8. Incident Integration

Website monitoring reuses the existing M2 incident ingestion pipeline.

The intended integration supports:

- Incident creation when a monitored website fails.
- Deduplication of repeated failures.
- Existing incident lifecycle validation.
- Incident recovery when the website becomes healthy again.
- Incident event history.
- Existing idempotency behavior.

No parallel incident management system is introduced.

## 9. Relate Graph Synchronization

Website monitoring preserves the existing graph synchronization architecture.

The implementation uses the existing GraphSyncOutbox and dedicated graph-writer mechanism.

No additional Relate connection, graph-writer thread or independent graph synchronization mechanism is introduced.

SQLite remains the operational source of truth.

## 10. M3 Agent Session Integration

Website monitoring integrates with the existing Agent Session Management functionality.

Session pause and resume operations are connected to monitoring state.

The existing M3 session lifecycle and logging infrastructure are preserved.

No separate session management system is introduced.

## 11. M4 Capability Registry Integration

The Agent Capability Registry is extended to support website monitoring.

The implementation adds the `website_monitoring` agent type and its associated capability definitions.

Existing agent types and capability definitions remain supported.

The registry remains code-defined and read-only.

## 12. FastAPI Lifecycle Integration

The monitoring scheduler is integrated with the FastAPI application lifecycle.

The scheduler is started and stopped through the application lifespan mechanism.

The existing Relate graph-writer lifecycle is preserved.

## 13. Test Results

Latest verified full backend test execution (December 8, 2026):

| Metric | Result |
|---|---:|
| Tests collected | 188 |
| Passed | 188 |
| Failed | 0 |
| Warnings | 5 |
| Execution time | 27.19 seconds |

### Website monitoring scheduler tests

| Metric | Result |
|---|---:|
| Tests collected | 15 |
| Passed | 15 |
| Failed | 0 |

The scheduler tests include coverage for:
- Monitoring intervals and due-check scheduling.
- Disabled websites.
- Prevention of overlapping checks.
- Independent database sessions.
- Scheduler pause, resume and restart.
- Manual and scheduled check concurrency.
- Executor submission failure and lock release.

### Website monitoring service tests

All 12 website monitoring service tests passed.

Coverage includes URL validation, blocked destinations, health-check results, timeout handling, persistence, incident creation, failure deduplication and recovery.

### Website API tests

The website API test passed, including verification that the request database session is closed before the manual health check runs.

### Existing milestone regression tests

All M1–M4 tests passed as part of the full backend test suite.

The focused website monitoring tests and scheduler tests are included in the total of 188 backend tests and must not be counted twice.

## 14. Known Warnings and Limitations

The latest full backend test execution reported five warnings:

- One Starlette/AnyIO deprecation warning.
- Four SQLAlchemy identity-conflict warnings in existing database/model tests.

These warnings did not cause test failures.

Passing tests do not by themselves establish production readiness. Further deployment, load, operational and security testing remains part of the later roadmap.

## 15. Git Status

M5 changes were inspected using:

```powershell
git status --short
git diff --stat
git diff --check
```

The working tree contains M5 modifications and new files.

No M5 commit or push has been performed.

The previous M4 checkpoint remains the latest committed milestone.

## 16. Final Milestone Status

**M5 — Website Monitoring Agent**

Implementation and backend test execution have been completed according to the current verification report.

Final approval remains subject to review of the actual implementation, security evidence, integration behavior and documentation.

No M6 implementation is included in this milestone.

---

**Planned next milestone (pending approval):** M6 — Dashboard Redesign around Agents and Sessions.