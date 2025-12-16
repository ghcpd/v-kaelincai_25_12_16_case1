Project: Appointment scheduling - greenfield replacement design + integration tests

How to run (UNIX-like):
1. ./setup.sh
2. ./run_all.sh

What is included:
- src/: Flask app implementing idempotency and outbox + simple circuit breaker
- mocks/: calendar mock with configurable modes
- tests/: pytest integration tests covering healthy path, idempotency, retry/backoff, circuit-breaker, timeout/retry
- data/: test scenarios
- logs/: generated logs
- results/: test artifacts

Notes:
- Scripts are POSIX shell; on Windows use Git Bash or adapt to PowerShell.
- The design doc (compare_report.md) contains rollout guidance and migration notes.
