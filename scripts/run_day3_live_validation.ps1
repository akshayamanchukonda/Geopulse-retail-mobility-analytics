# ==============================================================================
# GeoPulse Retail Mobility Analytics — Week 2 Day 3 Live Validation Runner
# Location: scripts/run_day3_live_validation.ps1
#
# Single-command launcher for complete live validation:
# - Validates SNOWFLAKE_PASSWORD in process memory
# - Connects to verified account MTQYIST-WL54051 / COMPUTE_WH / GEOPULSE_DB
# - Verifies schemas RAW, STAGING, ANALYTICS
# - Ingests 301,965 records with partial & duplicate load protections
# - Compares Snowflake aggregations with Python baseline (50/50 store-hours)
# - Runs Day 3 dbt models (stg_catchment_matches, mart_hourly_store_visitors)
# - Runs Day 3 dbt schema and singular data tests
# - Automatically suspends COMPUTE_WH on success or failure
# - Saves detailed execution report to docs/week2_day3_live_validation_report.md
# ==============================================================================

[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"

Write-Host "==============================================================================" -ForegroundColor Cyan
Write-Host "  GeoPulse: Launching Week 2 Day 3 Complete Live Snowflake Validation" -ForegroundColor Cyan
Write-Host "==============================================================================" -ForegroundColor Cyan

# 1. Check process-scoped password
if (-not $env:SNOWFLAKE_PASSWORD) {
    Write-Host "`n[SAFETY CHECK] SNOWFLAKE_PASSWORD is not configured in this process session." -ForegroundColor Yellow
    Write-Host "               Please set your session environment variable before running:" -ForegroundColor Yellow
    Write-Host '               $env:SNOWFLAKE_PASSWORD = "YourPassword"' -ForegroundColor Cyan
    Write-Host "               Validation safely halted without executing any Snowflake operations.`n" -ForegroundColor Yellow
    return
}

# 2. Configure session environment defaults
$env:USERPROFILE = (Get-Location).Path
if (-not $env:SNOWFLAKE_ACCOUNT) { $env:SNOWFLAKE_ACCOUNT = "MTQYIST-WL54051" }
if (-not $env:SNOWFLAKE_USER) { $env:SNOWFLAKE_USER = "AKSHAYA131207" }
if (-not $env:SNOWFLAKE_WAREHOUSE) { $env:SNOWFLAKE_WAREHOUSE = "COMPUTE_WH" }
if (-not $env:SNOWFLAKE_DATABASE) { $env:SNOWFLAKE_DATABASE = "GEOPULSE_DB" }

$pythonExe = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonExe)) {
    Write-Host "[ERROR] Virtual environment Python not found at: $pythonExe" -ForegroundColor Red
    exit 1
}

# 3. Launch the unified orchestrator
Write-Host "Executing Python unified validation orchestrator..." -ForegroundColor Green
& $pythonExe "scripts\execute_day3_validation.py"
$exitCode = $LASTEXITCODE

if ($exitCode -eq 0) {
    Write-Host "`n==============================================================================" -ForegroundColor Green
    Write-Host "  [RESULT: PASS] Week 2 Day 3 Live Snowflake Validation Completed Successfully!" -ForegroundColor Green
    Write-Host "  Report saved to: docs/week2_day3_live_validation_report.md" -ForegroundColor Green
    Write-Host "  Warehouse COMPUTE_WH has been suspended. Zero compute running." -ForegroundColor Green
    Write-Host "==============================================================================" -ForegroundColor Green
    return 0
} else {
    Write-Host "`n==============================================================================" -ForegroundColor Red
    Write-Host "  [RESULT: FAIL] Validation exited with error code $exitCode." -ForegroundColor Red
    Write-Host "  COMPUTE_WH has been automatically suspended for safety." -ForegroundColor Yellow
    Write-Host "==============================================================================" -ForegroundColor Red
    return $exitCode
}
