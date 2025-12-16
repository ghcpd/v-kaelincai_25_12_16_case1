#!/usr/bin/env bash
set -euo pipefail
# Start mock calendar in background
python -u mocks/mock_calendar.py &
MOCK_PID=$!
sleep 0.5
# Run tests and collect outputs
pytest -q --maxfail=1 || true
# Stop mock
kill $MOCK_PID || true
# Collect artifacts (dummy copies)
mkdir -p results
cp logs/log_post.txt results/ || true
python -c "import json; json.dump({'status':'done'}, open('results/results_post.json','w'))"

echo "Run complete. Artifacts in results/ and logs/."