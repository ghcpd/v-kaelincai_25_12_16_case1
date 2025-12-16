@echo off
REM run_tests.sh - Run all v2 integration tests
REM
REM Usage:
REM   .\run_tests.sh
REM
REM Output:
REM   • Console: Test results with pass/fail
REM   • results\results_post.json: Test metrics and results
REM   • logs\test_post.log: Detailed test logs

setlocal enabledelayedexpansion

echo.
echo ============================================================================
echo Coupon Service v2 - Integration Test Suite
echo ============================================================================
echo.

REM Check if Python is installed
python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed or not in PATH
    exit /b 1
)

REM Check if pytest is installed
python -m pytest --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: pytest is not installed. Run: pip install -r requirements.txt
    exit /b 1
)

REM Create output directories
if not exist results mkdir results
if not exist logs mkdir logs

echo Running v2 integration tests...
echo.

REM Run pytest with JSON output for metrics
python -m pytest tests\test_integration.py -v ^
    --tb=short ^
    --cov=src ^
    --cov-report=html:results\coverage_html ^
    --json-report ^
    --json-report-file=results\results_post.json ^
    2>&1 | tee logs\test_post.log

REM Capture exit code
set TEST_EXIT_CODE=!errorlevel!

echo.
echo ============================================================================
echo Test Execution Complete
echo ============================================================================
echo.

if %TEST_EXIT_CODE% EQU 0 (
    echo [PASS] All tests passed
) else (
    echo [FAIL] Some tests failed (exit code: %TEST_EXIT_CODE%)
)

echo.
echo Output files:
echo   • logs\test_post.log - Detailed test output
echo   • results\results_post.json - Test metrics
echo   • results\coverage_html\ - Code coverage report
echo.

exit /b %TEST_EXIT_CODE%
