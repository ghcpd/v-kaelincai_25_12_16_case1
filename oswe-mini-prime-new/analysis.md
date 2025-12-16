# Analysis & Greenfield Design

## 1) Clarifications & Missing Data (3.1) ✅

Missing data / assumptions (list):
- Database type and schema (assume relational with strong consistency, e.g., PostgreSQL)
- Traffic profile: QPS, concurrency, peak load (assume modest 50–500 rps bursty)
- SLA/SLO targets: latency & availability (assume 99.9% availability, p95 < 300ms for API)
- External dependencies (calendar provider SLAs/timeouts/rate limits)
- Existing authentication/authorization (assume OAuth2/JWT boundary)
- Observability baseline: what logs/metrics/traces exist (assume minimal currently)

Collection checklist (prioritized):
- Codebase: all endpoints, request/response schemas, idempotency usage
- Logs: recent 7-14 days, error traces, request ids
- Traffic: p50/p95/p99 latency, QPS, distribution by endpoint
- DB snapshots: production schema, sample rows for appointment state
- External API details: endpoints, sample failing responses, timeouts
- Test commands & recordings: reproduction steps, failing test cases

---

## 2) Background Reconstruction (3.2)

From visible assets (in `issue_project`):
- Business context: Appointment scheduling service integrated with calendar provider.
- Core flows: create appointment → persist local intent → create calendar event → confirm local state.
- Boundaries:
  - Internal: appointment service (local DB, outbox)
  - External: calendar provider
- Dependencies: calendar API, possibly user service/auth

Uncertainties:
- Whether creation is strongly transactional across services
- Expected compensation semantics on partial failures (rollback vs compensation + notify)

---

## 3) Current-State Scan & Root-Cause Analysis (3.3)

Category | Symptom | Likely Root Cause | Evidence / Needed Evidence
---|---|---|---
Functionality | Missed confirmations / "ghost" appointments | No reliable outbox or idempotency; calendar failures leave DB inconsistent | Need logs showing calendar failures and DB state snapshots; test reproduction
Performance | High tail latency on create | Synchronous blocking on calendar calls with no timeouts | Traces showing long-blocked requests, p95 latencies
Reliability | Lost retries; inconsistent retry behavior | No centralized retry/outbox mechanism; client-side retries insufficient | Outbox/queue absence in code; calendar errors in logs
Security | Sensitive fields logged in clear | Unstructured logging without masking | Scan logs for PII; ensure audit policy
Maintainability | Tight coupling to calendar; complex flows in single process | Monolith style calls w/o clear boundary for side-effects | Code structure analysis
Cost | Excessive retries causing billing | Synchronous retries without backoff or circuit-breaker | Metrics on retry counts; billing spikes

High-priority issue: "Create" blocks on calendar causing user-visible timeouts
- Hypothesis chain: synchronous call → no timeout → calendar slow → request times out → DB left in 'creating' state → user retries → duplicates
- Validation: reproduce with mock calendar returning large delay; measure request timeout and DB state
- Fix path: make calendar call asynchronous via outbox; add timeouts, backoff and circuit-breaker

---

## 4) New System Design (Greenfield Replacement) (3.4) 🔧

High-level goals:
- Clear capability boundaries (Appointment API, Background Worker, Calendar Adapter)
- Strong idempotency and eventual consistency guarantees via transactional outbox
- Retries with exponential backoff + circuit-breaker
- Compensation flows (Saga) for unrecoverable external failures
- Structured logging and tracing with request/appointment id

Service decomposition:
- API Gateway / Frontend (auth, rate-limit)
- Appointment Service (write to DB, validate, generate idempotency record, outbox entry)
- Outbox Worker (reads outbox, calls Calendar Adapter, marks dispatched or schedules compensation)
- Calendar Adapter (wraps external API with timeouts, circuit-breaker)
- Monitoring & Alerting (SLO dashboards)

Unified state machine (appointment states):
- CREATED -> PENDING_EXTERNAL -> CONFIRMED
- CREATED -> FAILED_EXTERNAL -> COMPENSATING -> COMPENSATED/FAILED
- CANCELLED

Idempotency/retry/timeout/circuit-breaker strategies:
- Require client-provided idempotency-key for create; server-generated keys allowed
- All external calls wrapped with timeouts (e.g., 1s) and a circuit-breaker (e.g., open after 5 failures)
- Use transactional outbox pattern: persist appointment + outbox row in same DB transaction
- Outbox worker retries with exponential backoff; after N retries, escalate to compensation queue

Compensation / Saga:
- If outbox fails permanently, mark appointment as FAILED_EXTERNAL and emit compensation event
- Compensation may be: notify user, revert local booking, free resources

Architecture and data flow (ASCII):

Client -> API -> DB (appointment + outbox) -> (return 202) -> Outbox Worker -> Calendar Adapter -> Calendar API
                               ^                                           |
                               |-------------------------------------------|

Key interfaces / Schemas / Validation:
- AppointmentCreateRequest (JSON):
  {
    "appointment_id": "string (<=64)",
    "start": "RFC3339 datetime",
    "end": "RFC3339 datetime",
    "user_id": "string",
    "metadata": { ... }
  }
- Idempotency-key: string <= 128
- OutboxEvent: { event_id, type, payload, attempts, next_attempt_at, dispatched }

Field constraints: appointment_id unique; start < end; user_id non-empty; metadata size limit 32Kb

Migration and parallel run:
- Phase 0: Shadow mode: route duplicate traffic to new service without affecting production (read-only comparison)
- Phase 1: Dual-write to new service (write to old and new), ensure new writes are idempotent and side-effects go through outbox
- Phase 2: Read from new service for non-critical paths, keep old in place
- Phase 3: Cutover: switch writes to new service, monitor errors
- Backout: disable new service routing and flush backlog (outbox) or compensate
- Backfill: replay events from old logs into outbox for eventual convergence

Rollback paths: reverse traffic, run compensations and re-sync database snapshots

---

## 5) Testing & Acceptance (3.5) ✅

Derive 6 repeatable integration tests from crash points/risks:

Test 1: Healthy path
- Target: end-to-end create flow
- Preconditions: calendar responds OK
- Steps: call create → assert 202 or confirmed → dispatch outbox → assert status=confirmed
- Observability: log contains appointment/request id, outbox dispatched metric

Test 2: Idempotency
- Target: duplicate client requests with same idempotency-key
- Preconditions: none
- Steps: call create twice with same key → assert single persisted appointment and same id returned
- Observability: no duplicate outbox entries; log shows idempotent replay

Test 3: Retry with backoff (calendar transient fail)
- Target: calendar returns temporary errors then succeeds
- Preconditions: calendar simulated transient failures
- Steps: create → outbox worker retries → eventual success
- Expected: retries count >0, final status confirmed
- Observability: retry metrics, attempt counts in outbox rows

Test 4: Timeout propagation & circuit-breaker
- Target: calendar slow response triggers timeout and circuit-breaker opens
- Preconditions: simulate long delays
- Steps: multiple requests; observe circuit breaker open and subsequent fast failures
- Expected: circuit-breaker trips; system returns 503 for external failures
- Observability: circuit_breaker_open metric

Test 5: Compensation / Saga
- Target: calendar permanently fails
- Preconditions: calendar returns permanent 500s
- Steps: create → outbox retries exhaust → mark FAILED_EXTERNAL → compensation runs
- Expected: appointment marked failed, compensation trigger executed
- Observability: compensation event in logs; reconciliation record

Test 6: Concurrency (duplicate appointment id)
- Target: conflicting concurrent creates
- Preconditions: simultaneous calls
- Steps: spawn parallel creates with same appointment_id
- Expected: only one appointment created, duplicates rejected or coalesced
- Observability: logs show collisions handled, idempotency lock metrics

Acceptance criteria (Given-When-Then):
- Given set of 100 concurrent create requests (baseline traffic), When service handles them for 10 minutes, Then success rate >= 99.9%, p95 latency < 300ms, retry rate <= baseline + 5%, duplication rate = 0.0%.

SLOs / SLAs:
- API availability 99.9%
- p95 create latency < 300ms
- Outbox eventual delivery within 5 minutes for 99% of cases

---

## 6) Structured logging schema

Log fields (JSON): timestamp, level, service, request_id, appointment_id, user_id (masked), message, error_code, extra
- request_id / appointment_id must be included in all logs
- Mask user_id partially, e.g., user-****

---

## 7) One-click test fixture
- `run_all.sh` starts mocks, runs tests, collects `results/*.json` and `logs/*.txt`, produces metrics summary `results/aggregated_metrics.json`

---

## 8) Deliverables generated in this repo
- `src/` minimal runtime
- `mocks/` simulated calendar
- `data/` canonical 5 cases
- `tests/` integration tests
- `run_all.sh`, `run_tests.sh`, `setup.sh`


# Next steps
1. Collect missing production data as per checklist
2. Implement production-grade DB schema and persistent outbox
3. Add tracing (OpenTelemetry) & circuit-breaker library
4. Run load tests and tune SLOs
