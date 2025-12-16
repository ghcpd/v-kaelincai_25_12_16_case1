#!/bin/bash

# run_tests.sh - Run all v2 integration tests
#
# Usage:
#   bash run_tests.sh
#
# Output:
#   • Console: Test results with pass/fail
#   • results/results_post.json: Test metrics and results
#   • logs/test_post.log: Detailed test logs

set -e

echo ""
echo "============================================================================"
echo "Coupon Service v2 - Integration Test Suite"
echo "============================================================================"
echo ""

# Check if Python is installed
if ! command -v python &> /dev/null; then
    echo "ERROR: Python is not installed"
    exit 1
fi

# Check if pytest is installed
if ! python -m pytest --version &> /dev/null; then
    echo "ERROR: pytest is not installed. Run: pip install -r requirements.txt"
    exit 1
fi

# Create output directories
mkdir -p results
mkdir -p logs

echo "Running v2 integration tests..."
echo ""

# Run pytest with JSON output for metrics
python -m pytest tests/test_integration.py -v \
    --tb=short \
    --cov=src \
    --cov-report=html:results/coverage_html \
    --json-report \
    --json-report-file=results/results_post.json \
    2>&1 | tee logs/test_post.log

# Capture exit code
TEST_EXIT_CODE=$?

echo ""
echo "============================================================================"
echo "Test Execution Complete"
echo "============================================================================"
echo ""

if [ $TEST_EXIT_CODE -eq 0 ]; then
    echo "[PASS] All tests passed"
else
    echo "[FAIL] Some tests failed (exit code: $TEST_EXIT_CODE)"
fi

echo ""
echo "Output files:"
echo "  • logs/test_post.log - Detailed test output"
echo "  • results/results_post.json - Test metrics"
echo "  • results/coverage_html/ - Code coverage report"
echo ""

exit $TEST_EXIT_CODE
