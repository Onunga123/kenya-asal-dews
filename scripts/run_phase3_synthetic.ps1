$ErrorActionPreference = 'Stop'
if (-not (Test-Path (Join-Path (Get-Location).Path 'config/phase3_analysis.json'))) { throw 'Run from repository root.' }
& python -m src.phase3.synthetic_pipeline
if ($LASTEXITCODE -ne 0) { throw "Phase 3 pipeline failed: $LASTEXITCODE" }
