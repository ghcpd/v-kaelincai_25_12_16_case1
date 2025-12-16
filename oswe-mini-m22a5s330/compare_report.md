OSWE Mini — Greenfield replacement report

1) Missing data / assumptions
- Missing: production traffic traces (QPS, p95/p99 latencies), DB snapshots, downstream service SLAs, authenticated call patterns, and security requirements (PII fields). 
- Assumptions made:
  - Service is stateless and calculations are idempotent when keyed by an idempotency key.
  - Downstream "event bus" exists but can be replaced by an outbox + connector; in this repo outbox is simulated in-memory.
  - SLO target chosen: 99.9% success on healthy path; p95 latency < 200ms (greenfield lightweight target).


2) Collection checklist (suggested for real migration)
- Code: full repo, dependencies, build artifacts, CI logs
- Tests: unit and integration suites, flaky test history
- Logs: structured logs, sampling, request IDs
- Traffic: p50/p95/p99, endpoints, peak QPS, user-agent distribution
- DB: snapshot, schema, foreign keys, constraints, size, growth
- Ops: deployment manifests, monitoring dashboards, alert rules, runbooks
- Security: auth flows, secrets management, data classification


3) Background reconstruction (inferred legacy behavior)
- Business context: coupon discount calculation endpoint used by clients to compute final price and trigger an outbound event (coupon_calculated).
- Core flows: client POST /api/coupons/calculate -> calculation -> outbound event -> client receives final price
- Boundaries & dependencies: no auth, single endpoint, depends on an outbound event bus; legacy code had poor validation and a divide-by-zero bug (discount_rate used as divisor).
- Uncertainties: whether zero discount was intentionally allowed, and whether downstream guaranteed delivery is required synchronously.


4) Current-state scan & root-cause (table)
| Category       | Symptom                                          | Likely root cause                                 | Evidence / Needed evidence |
|---------------:|--------------------------------------------------|---------------------------------------------------|-----------------------------|
| Functionality  | Incorrect computation (used division)            | Logic bug (final_price = original_price / discount_rate) | src/app.py lines show division operation; tests failing in issue_project/tests |
| Reliability    | 500 crash on discount_rate==0                    | ZeroDivisionError (unhandled)                     | failing tests reproduce ZeroDivisionError |
| Validation     | Missing parameter handling causes 500            | No schema/validation; direct .get usage           | tests expect 400 but actual 500 |
| Observability  | Minimal logging, no request IDs                  | No structured logging or request tracing          | app.py has no structured logs; tests add expectations for request IDs in v2 |
| Maintainability| Monolithic single-file logic                     | No separation of concerns, no schema definitions  | src/app.py contains all logic and comments indicate bugs |
| Cost           | Unknown (no telemetry)                           | No metrics/emitted events                         | no metrics endpoints or outbox in legacy code |

High-priority fixes (hypotheses + validation):
- Hypothesis: Adding JSON schema validation + defensive arithmetic prevents crashes and returns 400s.
  - Validate by writing tests that send missing/invalid fields and expect 400 (done in tests/test_coupon.py and new tests).
- Hypothesis: Replacing divide-by-zero logic with multiplication fixes correctness.
  - Validate by comparing final_price for sample inputs.


5) Greenfield replacement design (summary)
- Capability boundaries: stateless API for calculation + durable outbox for downstream events + reconciliation/audit read models.
- Service decomposition: API gateway (auth/rate-limit) -> calculation service (stateless) -> outbox/connector worker -> event bus -> consumers.
- State machine: Request (init) -> validate -> compute -> persist-outbox -> ack to caller (success) OR retry/compensate on failure.
- Idempotency: support client-supplied idempotency_key; store canonical response for key in idempotency store.
- Retry/backoff: transient downstream interactions use exponential backoff with caps; failures after max_retries map to 504.
- Compensation/Saga: outbox ensures eventual delivery; compensation would mark reversal events if downstream must be undone (not required for pure calculation).
- Circuit breaker/timeout: caller-facing timeouts should return 504 when downstream cannot be reached within retry budget.

ASCII flow
Client -> API Gateway -> Calculation Service -> (write) Outbox -> Connector -> Event Bus
                 |                                     ^
                 +------- Health/metrics / tracing -----+


6) Key interfaces / sample schema (JSON)
- Request (validated):
  {
    "original_price": number,   # >=0
    "discount_rate": number,    # 0.0 - 1.0 inclusive
    "idempotency_key": string   # optional, used for dedupe
  }
- Response (200):
  {
    "original_price": number,
    "discount_rate": number,
    "final_price": number,
    "saved_amount": number,
    "request_id": string
  }
- Error (4xx/5xx): { "error": string, "request_id": string }

Field constraints: original_price >=0, discount_rate in [0,1].


7) Migration & runbook (parallel run)
- Shadow traffic: enable a v2 endpoint and mirror a percentage of live traffic to it (read-only path) while keeping v1 in production.
- Dual-write: only if state must be written to existing DB; prefer outbox/backfill where v2 writes to new tables and a migration job backfills audit data for consumers.
- Cutover: after observing SLOs for a week on shadow traffic and passing reconciliation, switch routing to v2 and monitor errors and outbox lag.
- Rollback: revert routing; outbox consumer idempotency ensures safe retries; keep v1 available for quick fallback.


8) Testing & acceptance (derived test cases)
(Each test below is implemented in tests/test_post_change.py)

1) Healthy path
- Preconditions: valid payload
- Steps: call calculate
- Expected: 200, correct final_price & saved_amount
- Observability: one outbox event, metrics.requests++

2) Zero discount idempotency & safety
- Preconditions: discount_rate=0
- Steps: call calculate
- Expected: 200, final_price == original_price (no crash)
- Observability: no errors logged, request_id present

3) Missing/invalid params => validation 400
- Preconditions: missing discount_rate
- Steps: call calculate
- Expected: 400 with explanatory error
- Observability: metrics.errors++, structured error log

4) Retry/backoff on transient downstream timeout
- Preconditions: simulate transient timeout
- Steps: call calculate with simulated slow downstream
- Expected: succeed after a retry; metrics.retries >= 1
- Observability: warning log with attempt count

5) Timeout propagation after max retries (504)
- Preconditions: long simulated downstream that will time out
- Steps: call calculate with small max_retries
- Expected: 504 returned; no outbox event
- Observability: error log and metrics.errors++

Acceptance criteria (SLO-like):
- Given normal traffic, when running v2 for one week (or test harness), then success rate >= 99.9% and p95 latency < 200ms.
- For cutover: reconciliation must show outbox lag == 0 and idempotency mismatches == 0 for sampled traffic.


9) One-click test fixture & artifacts
- run_tests.sh executes pytest and leaves logs/log_post.txt and results/results_post.json for simple automated validation.


10) Observability & structured logging schema
- Each log contains: ts, level, request_id, message, meta
- Request/appointment IDs should be present on all paths (success + error) and PII must be masked before logging


Appendix: Quick rollout guidance
- Start with 1% shadow traffic; validate metrics & reconciliation for 24h; increase to 10% and monitor; when stable for 7d, cut traffic; keep v1 available for rollback.
