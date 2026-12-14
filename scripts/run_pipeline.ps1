$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$Timestamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$LogDir = "outputs\logs"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "pipeline_run_$Timestamp.log"

function Write-Log {
    param([string]$Message)
    $line = "$((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ')) $Message"
    $line | Tee-Object -FilePath $LogFile -Append
}

$Python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { $Python = "python" }
$env:PYTHONUNBUFFERED = "1"

# Phase 2 only: no feature engineering, model training, forecasting or DRI.
# Each step is independently rerunnable and unavailable sources remain explicit.
$Steps = @(
    @{ Label = "Schema and source contracts"; Command = { & $Python -c "from src import db; from src.ingestion import era5_stub, vulnerability; c=db.connect(); db.ensure_schema(c); print({'ERA5': era5_stub.status().as_dict(), 'vulnerability': vulnerability.status().as_dict()})" } },
    @{ Label = "Synthetic prototype rainfall"; Command = { & $Python -c "from src.ingestion import synthetic_rainfall; print(synthetic_rainfall.run())" } },

    @{ Label = "Synthetic NDMA demonstration"; Command = { & $Python -c "from src.ingestion import synthetic_ndma; print(synthetic_ndma.run())" } },
    @{ Label = "NDMA bulletin integrity audit"; Command = { & $Python -c "from src.ingestion import ndma_bulletin_audit; print(ndma_bulletin_audit.run())" } },
    @{ Label = "Administrative panel and quality audit"; Command = { & $Python -c "from src import db; from src.preprocessing import build_admin_panel, quality_checks; c=db.connect(); print(build_admin_panel.run(conn=c)); print(quality_checks.check_all(conn=c))" } }
)

Write-Log "Pipeline run started. Log: $LogFile"

foreach ($step in $Steps) {
    Write-Log "Starting: $($step.Label)"
    try {
        & $step.Command 2>&1 | ForEach-Object { $_ -replace '(?i)(key=)[^&\s]+', '$1REDACTED' } | Tee-Object -FilePath $LogFile -Append
        if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) {
            throw "Exit code $LASTEXITCODE"
        }
        Write-Log "Completed: $($step.Label)"
    }
    catch {
        Write-Log "FAILED: $($step.Label) ($_)"
        exit 1
    }
}

Write-Log "Pipeline run completed successfully. Phase 3 feature/model steps were intentionally not run."