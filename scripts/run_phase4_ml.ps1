$ErrorActionPreference = 'Stop'
if (-not (Test-Path (Join-Path (Get-Location).Path 'config/phase4_ml.json'))) { throw 'Run from repository root.' }
python -m src.phase4.pipeline
if ($LASTEXITCODE -ne 0) { throw "Phase 4 pipeline failed: $LASTEXITCODE" }
Write-Host 'Phase 4 outputs written to data/processed/phase4'