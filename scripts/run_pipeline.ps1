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

$Steps = @(
    @{ Label = "Ingestion"; Command = { python -c "from src.ingestion import run_all; run_all()" } },
    @{ Label = "Preprocessing"; Command = { python -c "from src.preprocessing import run_all; run_all()" } },
    @{ Label = "Feature engineering"; Command = { python -c "from src.features import run_all; run_all()" } },
    @{ Label = "Model training"; Command = { python -m src.models.train_rf } },
    @{ Label = "Forecasting"; Command = { python -m src.models.predict_future } },
    @{ Label = "Drought index computation"; Command = { python -m src.drought_index.compute_dri } }
)

Write-Log "Pipeline run started. Log: $LogFile"

foreach ($step in $Steps) {
    Write-Log "Starting: $($step.Label)"
    try {
        & $step.Command 2>&1 | Tee-Object -FilePath $LogFile -Append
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

Write-Log "Pipeline run completed successfully."