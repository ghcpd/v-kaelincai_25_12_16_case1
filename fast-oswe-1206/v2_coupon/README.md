# v2 Coupon Service (Greenfield Replacement)

This project contains a **greenfield replacement** for the legacy `issue_project` coupon service. The goal is to design a robust, testable, and well-documented service that addresses the shortcomings of the original implementation.

## Repository layout

```
/v2_coupon/
  src/                # New service implementation (Flask)
  tests/              # Integration tests for the service
  mocks/              # API mock / stub examples (immediate/pending/delayed)
  data/               # Test data fixtures and canonical cases
  logs/               # Sample run logs and artifacts
  results/            # Test run results and metrics
  requirements.txt    # Python deps
  setup.sh            # bootstrap script
  run_tests.sh        # run the tests locally
  run_all.sh          # one-click runner for the whole pipeline
  compare_report.md   # pre/post comparison template
  README.md           # this doc
```

## Quick start

```bash
# From the repo root (v2_coupon):
bash setup.sh      # create venv and install deps
bash run_tests.sh  # run the test suite
```

## Design notes
- **Input validation & error handling**: all inputs validated, clear 400 responses for bad input.
- **Idempotency**: the service is pure, **idempotent** (same payload yields same result). For side-effecting operations this repo shows examples of how to use idempotency keys and outbox patterns (see `src/outbox.py`).
- **Observability**: structured JSON logs with `request_id` and `error` fields (see `src/logging_utils.py`).
- **Extensibility**: service designed as a small library with tests and mocks ready for integration into a larger system.

[More detailed design docs are in the `docs/` section.]
