#!/usr/bin/env bash
# Run pre-change tests (if present) and new replacement tests, collect artifacts
set -e
echo "Running issue_project tests (pre-change) if available..."
python - <<'PY'
import subprocess, sys
try:
    subprocess.run([sys.executable, '-m', 'pytest', 'issue_project/tests'], check=True)
except Exception:
    print('pre-change tests failed or not present — continuing')
PY

echo "Running replacement tests..."
./run_tests.sh

echo "Collecting artifacts to results/"
mkdir -p results || true
cp -v oswe-mini-m22a5s330/logs/log_post.txt results/ 2>/dev/null || true
cp -v oswe-mini-m22a5s330/results/results_post.json results/ 2>/dev/null || true

echo "Done. See results/ and compare_report.md"