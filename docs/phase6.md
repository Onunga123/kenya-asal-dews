# phase6 docs
# Phase 6 integrated policymaker application

The Streamlit application presents accepted local Phase 3-5 artifacts without retraining or regenerating outputs during navigation.

## Views

- Executive overview: current county DRI, H1-H3 outlook, alerts, and downloads.
- County Intelligence: SPI-3/SPI-6 history, DRI components, food-security and vulnerability fields, forecasts.
- Multi-horizon Forecasts: independent Phase 4 H1/H2/H3 probabilities, dates, model lineage and linked forward DRI.
- Drought Risk Index: historical and forward Phase 5 DRI with quality and component availability.
- Food Security and Data: synthetic IPC-like fields, provenance, artifact inventory and exports.
- Interactive map: repository ADM1 GeoJSON with historical or selected-horizon forward DRI.
- Risk monitoring: deterministic Watch/Priority advisory rules; no external notifications.

## Interpretation and provenance

Required schemas, six-county coverage and all three horizons are validated before cached local Parquet reads. Phase 4 probabilities are drought-classification probabilities, not SPI forecasts. Phase 5 weights remain hazard 45%, food security 30%, vulnerability 25%; historical hazard is SPI-derived where available and forward hazard is explicitly a Phase 4 probability proxy.

All materialized data is synthetic prototype data. It is not official observation data, official IPC, government alerts, or independently validated real-world forecast performance.

## Advisory rules

Priority means all H1-H3 forward DRI categories are High/Very High. Watch means any forward horizon or latest historical DRI is elevated. Other counties are Routine. Messages are prototype decision-support signals, not official directives.

## Run and test

```powershell
Set-Location C:\Users\ChristopherOnunga\projects\kenya-asal-dews
& .\.venv\Scripts\python.exe -m streamlit run .\app.py
& .\.venv\Scripts\python.exe -m pytest -q
```

Use `scripts\run_phase6.ps1` to start with the project `.venv`.
