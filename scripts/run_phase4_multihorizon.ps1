$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$config = Join-Path $projectRoot 'config\phase4_multihorizon.json'
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
$features = Join-Path $projectRoot 'data\processed\phase3\synthetic_v1\features.parquet'
$manifest = Join-Path $projectRoot 'data\processed\phase3\synthetic_v1\manifest.json'
$output = Join-Path $projectRoot 'data\processed\phase4_multihorizon'

foreach ($item in @(@{Path=$config; Name='multi-horizon configuration'}, @{Path=$python; Name='repository virtual-environment Python'}, @{Path=$features; Name='Phase 3 feature store'}, @{Path=$manifest; Name='Phase 3 manifest'})) {
    if (-not (Test-Path -LiteralPath $item.Path -PathType Leaf)) { Write-Error "Missing $($item.Name): $($item.Path)"; exit 2 }
}
try { $null = Get-Content -LiteralPath $config -Raw | ConvertFrom-Json } catch { Write-Error "Invalid multi-horizon configuration: $config"; exit 2 }
if (-not (Test-Path -LiteralPath $output)) { New-Item -ItemType Directory -Path $output -Force | Out-Null }
if (-not (Test-Path -LiteralPath $output -PathType Container)) { Write-Error "Output path is not accessible: $output"; exit 2 }

Push-Location $projectRoot
try {
    & $python -m src.phase4.multihorizon
    if ($LASTEXITCODE -ne 0) { Write-Error "Phase 4 multi-horizon pipeline failed: $LASTEXITCODE"; exit $LASTEXITCODE }
} finally { Pop-Location }
Write-Host "Phase 4 multi-horizon outputs written to $output"