OSWE Mini: Greenfield replacement for Coupon Service

Purpose
- This repository contains a greenfield replacement design and a lightweight implementation for the legacy Coupon Service found in ../issue_project.
- Focus: design artifacts, repeatable integration tests that exercise high-risk crash points, a one-click test harness and comparison report.

How to run
- Create and activate a Python virtualenv (recommended):
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1   (Windows PowerShell)
- Install deps:
  pip install -r requirements.txt
- Run tests (one-click):
  ./run_tests.sh   (or run_all.sh)

Structure
- src/          -> v2 service runtime (stateless helper functions + structured logging)
- mocks/        -> fake downstream / delayed endpoints used by tests
- data/         -> test_data.json and expected outputs
- tests/        -> pytest integration tests (idempotency, retry, timeout/circuit-breaker, saga/outbox, reconciliation)
- logs/         -> sample logs captured from test runs
- results/      -> post-change results, aggregated metrics
- compare_report.md -> correctness diff, latency and rollout guidance
- setup.sh, run_tests.sh, run_all.sh -> convenience scripts

Notes
- This is intentionally lightweight and self-contained so it can run in CI without external infra.
- The design decisions (state machine, idempotency keys, outbox pattern, retry semantics) are documented in compare_report.md and in tests that assert behavior.
