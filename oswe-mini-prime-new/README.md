# oswe-mini-prime-new

Greenfield replacement design + integration test harness for `issue_project` appointment flows.

Quick start (Windows PowerShell):

1. Setup environment (on Windows use Git Bash or WSL, or run the `pip install -r requirements.txt` directly):
   ./setup.sh
2. Run all tests and collect artifacts:
   ./run_all.sh

Tip: `run_all.sh` starts the mock calendar then executes tests; use `python mocks/mock_calendar.py` to run the calendar mock separately if you want to exercise HTTP-based integrations.

Files:
- `analysis.md` — architecture, root-cause analysis, migration & test plan
- `src/` — minimal runtime implementing idempotency/outbox/retry
- `mocks/` — simulated external services (calendar)
- `data/test_data.json` — canonical test cases
- `tests/` — integration tests for high-risk scenarios
- `run_all.sh` — runs mocks and tests and produces `results/` and `logs/`

See `compare_report.md` for rollout suggestions and metrics to collect.
