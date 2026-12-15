$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$config = Join-Path $projectRoot 'config\phase5_dri.json'
$p3 = Join-Path $projectRoot 'data\processed\phase3\synthetic_v1'
$p4 = Join-Path $projectRoot 'data\processed\phase4_multihorizon'
$output = Join-Path $projectRoot 'data\processed\phase5_dri'
$required = @(
    @{Path=$python; Name='repository virtual-environment Python'},
    @{Path=$config; Name='Phase 5 configuration'},
    @{Path=(Join-Path $p3 'indices.parquet'); Name='Phase 3 indices'},
    @{Path=(Join-Path $p3 'manifest.json'); Name='Phase 3 manifest'},
    @{Path=(Join-Path $p4 'predictions\latest_all_horizons.parquet'); Name='Phase 4 latest predictions'},
    @{Path=(Join-Path $p4 'manifest.json'); Name='Phase 4 manifest'}
)
foreach ($item in $required) { if (-not (Test-Path -LiteralPath $item.Path -PathType Leaf)) { Write-Error "Missing $($item.Name): $($item.Path)"; exit 2 } }
try { $null = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json } catch { Write-Error "Invalid Phase 5 configuration: $config"; exit 2 }
Push-Location $projectRoot
try {
    & $python -m src.phase5.dri --config $config --output-root $output
    if ($LASTEXITCODE -ne 0) { Write-Error "Phase 5 DRI pipeline failed: $LASTEXITCODE"; exit $LASTEXITCODE }
} finally { Pop-Location }
Write-Host "Phase 5 DRI outputs written to $output"