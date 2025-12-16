#!/usr/bin/env bash

# This runner executes both the legacy issue_project tests and the new v2 tests
# and collects results into the results/ directory.

set -e

ROOT=$(pwd)

echo "Running tests for issue_project (legacy)"
cd "$ROOT/issue_project"
# Use current python, expect deps in environment (pytest already installed)
pytest -q -q --maxfail=1 --disable-warnings || true
# collect output
mkdir -p "$ROOT/v2_coupon/results"
pytest -q -q --maxfail=1 --disable-warnings > "$ROOT/v2_coupon/results/results_legacy.txt" || true

cd "$ROOT/v2_coupon"

# install requirements if not present
if [ ! -d ".venv" ]; then
  echo "Setting up venv for v2..."
  ./setup.sh
fi

source .venv/bin/activate

echo "Running v2 tests (with coverage)"
pytest -q -q --maxfail=1 --disable-warnings
pytest -q -q --maxfail=1 --disable-warnings > "results/results_v2.txt" || true

# example for comparing performance (p50/p95) can be added later

print "Done. Results saved under v2_coupon/results/"
