# PowerShell script to run legacy and v2 tests and collect results

# Determine script location and set root paths
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root = (Resolve-Path (Join-Path $ScriptDir '..')).Path
$LegacyDir = Join-Path $Root 'issue_project'
$V2Dir = Join-Path $Root 'v2_coupon'
$ResultsDir = Join-Path $V2Dir 'results'

# Ensure results directory exists
New-Item -ItemType Directory -Path $ResultsDir -Force | Out-Null

# Run legacy issue_project tests if present
if (Test-Path $LegacyDir) {
    Write-Host "Running legacy issue_project tests..."
    Push-Location $LegacyDir
    python -m pytest -q -q --maxfail=1 --disable-warnings | Tee-Object -FilePath (Join-Path $ResultsDir 'results_legacy.txt')
    Pop-Location
} else {
    Write-Warning "Legacy issue_project dir not found at $LegacyDir"
}

# Ensure v2 venv present
Push-Location $V2Dir
if (-Not (Test-Path '.\.venv')) {
    Write-Host "Setting up venv for v2..."
    python -m venv .\.venv
    . .\.venv\Scripts\Activate.ps1
    python -m pip install -q -r requirements.txt
} else {
    . .\.venv\Scripts\Activate.ps1
}

Write-Host "Running v2 tests..."
python -m pytest -q -q --maxfail=1 --disable-warnings | Tee-Object -FilePath (Join-Path $ResultsDir 'results_v2.txt')

Pop-Location
Write-Host "Done. Results saved under v2_coupon/results/"
