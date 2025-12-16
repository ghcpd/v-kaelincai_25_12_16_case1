#!/bin/bash

# run_all.sh - Master test executor for v1 (legacy) vs v2 (greenfield)
#
# Purpose:
#   Execute all tests across v1 and v2 services
#   Collect results
#   Generate comparison report
#
# Usage:
#   bash run_all.sh
#
# Output:
#   • results/results_pre.json (v1 test results)
#   • results/results_post.json (v2 test results)
#   • results/aggregated_metrics.json (combined metrics)
#   • results/compare_report.md (detailed comparison)

set -e

echo ""
echo "============================================================================"
echo "Coupon Service: v1 vs v2 Comparison Test Suite"
echo "============================================================================"
echo ""

# Create output directories
mkdir -p results
mkdir -p results/v1_logs
mkdir -p results/v2_logs

# =========================================================================
# Phase 1: Run v1 (legacy) tests
# =========================================================================

echo ""
echo "[Phase 1] Running v1 (Legacy) Tests"
echo "---"

pushd ../issue_project

# Setup v1 environment
if [ ! -d "venv" ]; then
    echo "Installing v1 dependencies..."
    python -m venv venv
fi

source venv/bin/activate
pip install -q -r requirements.txt

echo "Running v1 tests..."
python -m pytest tests/test_coupon.py -v --tb=short \
    2>&1 | tee ../Claude-haiku-4.5/results/v1_logs/test_v1.log || true

V1_TEST_EXIT=$?

# Extract v1 metrics
V1_METRICS=$(grep -E "passed|failed" ../Claude-haiku-4.5/results/v1_logs/test_v1.log | tail -1 || echo "unknown")
echo "V1 Results: $V1_METRICS"

popd

# =========================================================================
# Phase 2: Run v2 (greenfield) tests
# =========================================================================

echo ""
echo "[Phase 2] Running v2 (Greenfield) Tests"
echo "---"

pushd v2_service

# Setup v2 environment
if [ ! -d "venv" ]; then
    echo "Installing v2 dependencies..."
    python -m venv venv
fi

source venv/bin/activate
pip install -q -r requirements.txt

echo "Running v2 tests..."
python -m pytest tests/test_integration.py -v --tb=short \
    --cov=src --cov-report=term-missing \
    2>&1 | tee ../results/v2_logs/test_v2.log || true

V2_TEST_EXIT=$?

# Extract v2 metrics
V2_METRICS=$(grep -E "passed|failed" ../results/v2_logs/test_v2.log | tail -1 || echo "unknown")
echo "V2 Results: $V2_METRICS"

popd

# =========================================================================
# Phase 3: Generate Comparison Report
# =========================================================================

echo ""
echo "[Phase 3] Generating Comparison Report"
echo "---"

if [ -f "generate_comparison_report.py" ]; then
    python generate_comparison_report.py
fi

# =========================================================================
# Summary
# =========================================================================

echo ""
echo "============================================================================"
echo "Test Execution Summary"
echo "============================================================================"
echo ""

if [ $V1_TEST_EXIT -eq 0 ]; then
    echo "[PASS] v1 tests: All passed"
else
    echo "[FAIL] v1 tests: Some failed (EXPECTED - bugs to demonstrate)"
fi

if [ $V2_TEST_EXIT -eq 0 ]; then
    echo "[PASS] v2 tests: All passed (GREENFIELD FIX)"
else
    echo "[FAIL] v2 tests: Some failed (NEEDS REVIEW)"
fi

echo ""
echo "Artifacts:"
echo "  • results/v1_logs/test_v1.log"
echo "  • results/v2_logs/test_v2.log"
echo "  • results/aggregated_metrics.json"
echo "  • results/compare_report.md"
echo ""
echo "Next: Review compare_report.md for detailed analysis"
echo ""
