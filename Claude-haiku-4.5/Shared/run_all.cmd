@echo off
REM run_all.sh - Master test executor for v1 (legacy) vs v2 (greenfield)
REM
REM Purpose:
REM   Execute all tests across v1 and v2 services
REM   Collect results
REM   Generate comparison report
REM
REM Usage:
REM   .\run_all.cmd
REM
REM Output:
REM   • results\results_pre.json (v1 test results)
REM   • results\results_post.json (v2 test results)
REM   • results\aggregated_metrics.json (combined metrics)
REM   • results\compare_report.md (detailed comparison)

setlocal enabledelayedexpansion

echo.
echo ============================================================================
echo Coupon Service: v1 vs v2 Comparison Test Suite
echo ============================================================================
echo.

REM Create output directories
if not exist results mkdir results
if not exist results\v1_logs mkdir results\v1_logs
if not exist results\v2_logs mkdir results\v2_logs

REM =========================================================================
REM Phase 1: Run v1 (legacy) tests
REM =========================================================================

echo.
echo [Phase 1] Running v1 (Legacy) Tests
echo ---

cd ..\issue_project

REM Check if v1 requirements are met
if not exist venv (
    echo Installing v1 dependencies...
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -q -r requirements.txt
) else (
    call venv\Scripts\activate.bat
)

echo Running v1 tests...
python -m pytest tests\test_coupon.py -v --tb=short ^
    2>&1 | tee ..\Claude-haiku-4.5\results\v1_logs\test_v1.log

set V1_TEST_EXIT=!errorlevel!

REM Extract v1 metrics (count passing/failing tests)
for /f "tokens=*" %%A in ('..\Claude-haiku-4.5\results\v1_logs\test_v1.log ^| findstr "passed\|failed"') do (
    set V1_METRICS=%%A
)

echo V1 Results: !V1_METRICS!

REM Return to v2 directory
cd ..\Claude-haiku-4.5\v2_service

REM =========================================================================
REM Phase 2: Run v2 (greenfield) tests
REM =========================================================================

echo.
echo [Phase 2] Running v2 (Greenfield) Tests
echo ---

echo Installing v2 dependencies...
if not exist venv (
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -q -r requirements.txt
) else (
    call venv\Scripts\activate.bat
)

echo Running v2 tests...
python -m pytest tests\test_integration.py -v --tb=short ^
    --cov=src --cov-report=term-missing ^
    2>&1 | tee ..\results\v2_logs\test_v2.log

set V2_TEST_EXIT=!errorlevel!

REM Extract v2 metrics
for /f "tokens=*" %%A in ('..\results\v2_logs\test_v2.log ^| findstr "passed\|failed"') do (
    set V2_METRICS=%%A
)

echo V2 Results: !V2_METRICS!

cd ..

REM =========================================================================
REM Phase 3: Generate Comparison Report
REM =========================================================================

echo.
echo [Phase 3] Generating Comparison Report
echo ---

python generate_comparison_report.py

echo.
echo ============================================================================
echo Test Execution Summary
echo ============================================================================
echo.

if %V1_TEST_EXIT% EQU 0 (
    echo [PASS] v1 tests: All passed
) else (
    echo [FAIL] v1 tests: Some failed (EXPECTED - bugs to demonstrate)
)

if %V2_TEST_EXIT% EQU 0 (
    echo [PASS] v2 tests: All passed (GREENFIELD FIX)
) else (
    echo [FAIL] v2 tests: Some failed (NEEDS REVIEW)
)

echo.
echo Artifacts:
echo   • results\v1_logs\test_v1.log
echo   • results\v2_logs\test_v2.log
echo   • results\aggregated_metrics.json
echo   • results\compare_report.md
echo.
echo Next: Review compare_report.md for detailed analysis
echo.
