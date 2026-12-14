# Phase 2 reproducible runbook

Every run reports explicit source states: `LIVE`, `CACHE`, `SUPPLIED`,
`STUB`, `BLOCKED` or `PENDING`. ERA5 is an explicit `STUB` and contains no
observations. WorldPop/WPdx are approved source contracts but remain `PENDING`
until a licensed, checksummed release is supplied. Official CHIRPS history
remains `BLOCKED` when its host cannot be reached; the Baobabtech Route 1
artifact remains preserved as recorded in the build log.

`scripts/run_pipeline.ps1` is the repository-native Phase 2 workflow. It uses
the existing `.venv` when available, runs only schema/source-contract and
administrative-panel/quality steps, writes a UTC log under `outputs/logs/`,
redacts `key=` values, and is safe to rerun. It deliberately does not run
Phase 3 feature engineering, model training, forecasting or DRI calculation.

Interrupted downloads leave `.part` files rather than falsely complete files.
Re-running relevant ingestion uses existing caches and checksum/provenance
checks. A failed live source remains blocked; it is not converted to cache or
synthetic observations. Review `dataset_source`, source manifests, the NDMA
inventory, and the generated panel before approval.

The ERA5 contract is in `src/ingestion/era5_stub.py`; the WorldPop/WPdx
catalog and supplied-file validator are in `src/ingestion/vulnerability.py`.