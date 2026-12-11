#!/usr/bin/env bash
set -euo pipefail

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_DIR="outputs/logs"
LOG_FILE="${LOG_DIR}/pipeline_run_${TIMESTAMP}.log"
mkdir -p "${LOG_DIR}"

STEPS=(
  "python -c \"from src.ingestion import run_all; run_all()\"|||Ingestion"
  "python -c \"from src.preprocessing import run_all; run_all()\"|||Preprocessing"
  "python -c \"from src.features import run_all; run_all()\"|||Feature engineering"
  "python -m src.models.train_rf|||Model training"
  "python -m src.models.predict_future|||Forecasting"
  "python -m src.drought_index.compute_dri|||Drought index computation"
)

log() {
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $1" | tee -a "${LOG_FILE}"
}

log "Pipeline run started. Log: ${LOG_FILE}"

for step in "${STEPS[@]}"; do
  cmd="${step%%|||*}"
  label="${step##*|||}"
  log "Starting: ${label}"
  if eval "${cmd}" 2>&1 | tee -a "${LOG_FILE}"; then
    log "Completed: ${label}"
  else
    exit_code=$?
    log "FAILED: ${label} (exit code ${exit_code})"
    exit "${exit_code}"
  fi
done

log "Pipeline run completed successfully."