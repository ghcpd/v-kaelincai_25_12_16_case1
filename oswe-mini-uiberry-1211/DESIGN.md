OSWE Mini Uiberry — Greenfield Replacement Design

1. Executive summary
1.1 Role: Senior architecture/delivery engineer
1.2 Objective: Replace legacy appointment scheduling with a robust microservice offering idempotency, outbox transactional guarantees, retry/backoff, circuit-breaker and clear observability.

2. Clarifications & missing data (3.1)
2.1 Missing data / assumptions
- No DB schema beyond simple appointment records provided.
- No production traffic profiles (RPS, burst characteristics).
- No auth/authz requirements provided.
- SLA targets unknown (assume 99.9% availability and 500ms p50, 2s p95 for successful requests).
- Unknown downstream calendar API semantics (at-least-once, idempotent, timeouts).

2.2 Collection checklist (to be gathered before cutover)
- Codebase: all services, libraries, infra-as-code
- Logs: request traces, error logs, correlation IDs
- Traffic: RPS/day, P95/P99 latency per endpoint
- DB snapshots: schema, row counts, indices, partitioning info
- Downstream dependencies: calendar API docs, SLA, throttling
- Production monitoring: metrics (latency, error rates), SLOs
- Secrets / credentials: key rotation, least-privilege
- Runbooks and rollback playbooks

3. Background reconstruction (3.2)
3.1 Inferred business context
- System schedules appointments by calling a downstream calendar booking service.
- Key flows: create appointment, cancel appointment, status query.
- Likely constraints: downstream unreliability, timeouts and non-idempotent calls.

3.2 Core flows and boundaries
- API boundary: REST endpoints to accept appointment requests.
- Processing: write to authoritative DB + push to outbox. Worker reads outbox -> calls calendar -> updates status.
- Failure/recovery: retries with backoff, circuit-breaker to avoid amplifying downstream failures.

3.3 Uncertainties
- Whether calendar contains service-side idempotency key acceptance.
- Expected concurrency levels and DB scaling strategy.

4. Current-state scan & Root-causes (3.3)
Table: Category | Symptom | Likely Root Cause | Evidence / Needed Evidence
- Functionality | Duplicate appointments on retries | No idempotency keys & synchronous booking | Need logs showing duplicate appointments, unique constraints missing
- Performance | Long tail latency | Blocking calls to calendar without timeouts/async workers | traces showing threads blocked on outbound call
- Reliability | Outages propagate causing cascading failures | No circuit breaker, retry strategy | runtime logs showing many outbound failures
- Security | Missing structured logging and request IDs -> harder for forensics | No correlation ids in logs | log examination
- Maintainability | Monolithic processes mixing API and blocking I/O | No worker/outbox separation | code shows direct downstream calls from API thread
- Cost | Tight coupling leads to overprovision during spikes | Need traffic metrics & CPU/memory profiling

High-priority issues and hypotheses
- Issue: Duplicate bookings in retries
  - Hypothesis: API does synchronous calendar call without idempotency leading to repeat actions on retries; fix: add idempotency keys, store request id, and transactional outbox.
  - Validation: Inject fault where mock times out then succeed; inspect DB for duplicates; run idempotency tests.

- Issue: Outages cause increased latency and cascading failures
  - Hypothesis: No circuit breaker; worker keeps retrying and saturates threads
  - Validation: Simulate downstream persistent failure and observe CPU, failed attempts, and whether circuit opens.

5. New system design (Greenfield) (3.4)
5.1 Target state—capabilities
- API: Accept create/cancel/query with Idempotency-Key support and immediate accept/reject semantics (returns 202/201 for accepted).
- Durable store: relational DB for authoritative state; appointment records + outbox table.
- Outbox: Persistent queue implemented via DB outbox pattern. Worker/processor is the only component making outbound calls.
- Worker: Handles retries, exponential backoff, timeout per call, and a circuit breaker per downstream service.
- Compensation/Saga: compensating actions recorded and triggered if booking ultimately fails (notify, escalation, refund if needed).
- Observability: Structured logs with unique request/appointment IDs, metrics (attempts, latencies), traces.

5.2 Service decomposition
- api-service: REST front-end; writes to DB and outbox; enforces idempotency; returns immediate acceptance with request_id.
- worker-service: reads outbox and drives downstream calls; keeps retries, backoff, circuit-breaker state; writes status updates and emits events.
- mock-service: for integration tests and staged rollout.
- optional: scheduler-service for delayed tasks/backfills.

5.3 Idempotency / Retry / Timeout / Circuit Breaker / Compensation
- Idempotency: accept Idempotency-Key header; database constraint on idempotency_key ensures single write. Also keep request_id for tracing.
- Retry/backoff: worker uses exponential backoff (2^attempts up to cap) with jitter.
- Timeout: per-call timeout to downstream (e.g., 3s) to avoid thread blocking.
- Circuit breaker: track failure count; open after N failures for T seconds; slow re-integration checks on reset; fail fast when open.
- Compensation: If outbound permanently fails, mark appointment FAILED and schedule compensating actions (e.g., mark slot available, notify user). Use Saga/outbox conversation if multi-step transactions.

5.4 Architecture & data flow (ASCII diagram)

Client -> api-service (idempotency key + request_id stored) -> DB (appointments + outbox) -> worker-service -> calendar API
|<- immediate 202 | asynchronous status updates via GET or event stream

5.5 Key interfaces / Schemas / Validation
- POST /appointments
  - body: { client_id: string, slot_id: string, metadata?: object }
  - headers: Idempotency-Key (optional), X-Request-ID (recommended)
  - response: 201 Accepted { appointment_id: int, status: 'pending', request_id }
- GET /appointments/{id}
  - response: { appointment_id, status: pending|retrying|scheduled|failed, payload }

Field constraints:
- client_id: non-empty string
- slot_id: UUID or string
- idempotency-key: <= 64 chars; normalized

6. Migration & Parallel run (3.4)
6.1 Migration pattern: shadow traffic & read-only verification
- Shadow run: route a copy of production traffic to the new api-service; do not affect downstream (use mock or feature-flagged shadow writes).
- Backfill: Replay historical events to new outbox to ensure worker can process backlog (create a safe backfill tool).
- Cutover: After shadowing and validation, flip read/write to new service with dual-write (both systems accept writes) and reconcile data with reconciliation jobs.
- Rollback paths: Keep old system in read-only mode and replay missing events back if rollback needed.

7. Testing & Acceptance (3.5)
7.1 Integration test cases (>=5)
- Test 1: Healthy path
  - Preconditions: calendar mock immediate
  - Steps: POST /appointments -> poll GET until scheduled
  - Expected: scheduled; logs/outbox shows 1 attempt
  - Observability: 'outbox_sent' logged, metric attempts=1
- Test 2: Idempotency
  - Preconditions: calendar immediate
  - Steps: POST with same Idempotency-Key twice
  - Expected: second call returns same appointment_id; DB has single record
  - Observability: unique constraint prevents duplicates
- Test 3: Retry with backoff then success
  - Preconditions: mock set to fail_once
  - Steps: POST -> worker retries -> eventual scheduled
  - Observability: attempts>1, events 'outbox_send_failure' followed by 'outbox_sent'
- Test 4: Timeout & retry
  - Preconditions: mock delayed beyond worker timeout
  - Steps: POST -> worker times out -> appointment becomes retrying -> attempts increment
  - Observability: outbox_send_exception in logs, attempts increment
- Test 5: Circuit breaker & compensation
  - Preconditions: mock always failing
  - Steps: POST -> worker fails repeatedly -> circuit opens -> appointment marked retrying/failed and compensation recorded
  - Observability: circuit state open; no immediate recovery when downstream recovers; compensating action event exists

7.2 Acceptance criteria (Given-When-Then & SLAs)
- Given: downstream mock healthy, When POST /appointments, Then appointment enters scheduled state within 5s (p50 < 500ms, p95 < 2s)
- Given: repeated same Idempotency-Key, When POST twice, Then only one appointment is created and second returns same id (idempotency success)
- Reliability SLO: <=0.1% of requests result in permanent data-loss or unresolvable state after retries

8. Observability & Structured logging
- Each request contains request_id and idempotency_key
- Logs are structured JSON lines: { ts, event, request_id, appointment_id, status, attempts }
- Metrics to capture: request latency, worker attempts, outbox queue length, circuit state, retries
- Audit/Reconciliation: periodic job to scan outbox and failed items and produce reconciliation reports

9. One-click test fixture
- run_all.sh: sets up virtualenv, runs tests, collects logs and results into results/ and prints success rates and basic metrics
- results_post.json: includes per-test status, retries counts

10. Security & Data governance
- Mask PII in logs; only store hashed/safe IDs
- Rotate secrets and restrict calendar service credentials via IAM

11. Rollout strategy
- Start with internal-only shadowing
- Run canary on small % of traffic with dual-write and reconciliation
- Monitor key metrics (failure rate, retries, queue depth) and automate rollback on threshold breaches

Appendices
A. Example API JSON
POST /appointments
{
  "client_id": "user1",
  "slot_id": "2025-12-16T15:00:00Z",
  "metadata": {"reason": "consultation"}
}

Response
{ "appointment_id": 123, "status": "pending", "request_id": "..." }

B. Diagrams
(See architecture ASCII in 5.4)

C. Test fixtures
- Provided in tests/test_post_change.py and data/test_data.json

