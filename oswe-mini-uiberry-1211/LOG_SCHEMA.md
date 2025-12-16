Structured Logging Schema

Each log entry is a JSON object written as a single line. Core fields:
- ts: ISO8601 timestamp in UTC
- event: semantic event name (e.g., create_received, create_enqueued, outbox_send_attempt, outbox_send_failure, outbox_sent, outbox_send_exception)
- request_id: unique UUID per incoming client request
- appointment_id: internal integer id for appointment (when available)
- attempts: integer attempts performed (outbox)
- status: textual status (pending, retrying, scheduled, failed)
- error: optional error message (masked)

Masking guidance:
- Do not log PII such as client emails or phone numbers. If needed, log hashes.
- Truncate long payload fields and store them in secure archive if required for debugging.

Example:
{"ts":"2025-12-16T09:00:00Z","event":"outbox_send_failure","request_id":"...","appointment_id":123,"attempts":2,"next_retry":"2025-12-16T09:00:10Z","status_code":500}
