Integration Test Plan (derived from crash points / risks)

Test cases (repeatable):

1) Healthy booking
- Target issue: confirm basic happy path
- Preconditions: calendar mock mode=immediate
- Steps: POST /appointments -> poll GET until status scheduled
- Expected outcome: appointment becomes 'scheduled' within 5s
- Observability: outbox entry status 'sent', attempts==1, logs contain 'outbox_sent'

2) Idempotency
- Target issue: duplicate bookings from retries
- Preconditions: calendar immediate
- Steps: POST with same Idempotency-Key twice
- Expected: second returns same appointment_id, DB has single record
- Observability: DB unique constraint prevents duplicates; logs include create_enqueued only once

3) Retry/backoff then success
- Target: handling transient downstream failures
- Preconditions: calendar set to fail_once
- Steps: POST -> worker retries -> eventual scheduled
- Expected: attempts >=2, final status scheduled
- Observability: sequence: outbox_send_failure -> outbox_sent

4) Timeout & retry
- Target: long-tail latency handling
- Preconditions: calendar delayed (sleep longer than worker timeout)
- Steps: POST -> worker times out -> appointment becomes 'retrying'
- Expected: attempts increment and next_retry scheduled
- Observability: outbox_send_exception in logs

5) Circuit breaker & compensation
- Target: protect system from cascading failures
- Preconditions: calendar mode=fail
- Steps: POST -> worker fails repeatedly -> circuit opens -> status remains retrying/failed
- Expected: circuit opened, no continuous outbound requests; compensating action recorded
- Observability: circuit table shows failures>=threshold and opened_at set.

Acceptance: All tests pass; idempotency enforced; no duplicate DB rows; retry/backoff behavior demonstrable by attempts counter; circuit breaker opens on repeated failures and prevents immediate recovery.
