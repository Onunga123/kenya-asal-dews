# Phase 5 — Drought Risk Index

## Purpose and boundary

Phase 5 produces auditable county-level historical and forward-looking Drought
Risk Index (DRI) analytical outputs for the six configured ASAL counties. It
consumes the accepted Phase 3 synthetic analytical dataset and accepted Phase 4
multi-horizon prediction artifacts. It does not retrain models, modify upstream
outputs, or implement the Phase 6 user interface.

The six-county registry is inherited from `config/phase3_analysis.json`:
Turkana (KE-43), Marsabit (KE-25), Mandera (KE-24), Wajir (KE-46), Garissa
(KE-07), and Isiolo (KE-09).

## DRI equation and normalization

All component scores are on a 0–100 higher-is-worse scale:

`DRI = 0.45 * H + 0.30 * F + 0.25 * V`

- **Hazard (45%)**: historical records transform each available SPI-3 and
  SPI-6 value with `clip((0 - SPI) / 2, 0, 1) * 100`. SPI ≤ -2 is 100,
  SPI = 0 or above is 0, and both timescales contribute equally. If one is
  unavailable, the available component is retained and marked partial; if both
  are unavailable hazard is unavailable. Missing indicators are never zero-risk.
- **Food security (30%)**: the inspected Phase 3 `ipc_like_phase` categories
  map to Minimal=0, Stressed=50, Crisis=100. Unknown values are missing, not
  Minimal. These are synthetic IPC-like values, not official IPC observations.
- **Vulnerability (25%)**: the inspected Phase 3 `vulnerability_index` is a
  higher-is-more-vulnerable [0,1] index and is multiplied by 100.

If any component required for the composite is unavailable, DRI is unavailable
and the output records component quality. No missing value is silently replaced
by zero.

## Historical DRI

Historical DRI is calculated independently for each valid Phase 3 county-month
record from same-month indicators. It covers the accepted 3,312 rows from
January 1981 through December 2026, subject to component validity. No future
observations are used. Each record retains source dataset ID, variables, source
date, synthetic flags, and component quality fields.

## H1/H2/H3 forward DRI

The pipeline consumes
`data/processed/phase4_multihorizon/predictions/latest_all_horizons.parquet`.
For every county and H1, H2, and H3, the Phase 4 drought probability is
multiplied by 100 to form the forward hazard score. This is a transparent
prototype risk proxy; it is **not** an SPI forecast or calibrated physical
drought severity forecast.

Food security and vulnerability have no accepted trained forecast in the
project. The latest issue-date-known Phase 3 values are therefore carried
forward to each target month. Every forecast records the issue/reference date,
source, and assumption flags. These components are not model-generated
forecasts.

Phase 4 model IDs, development-refit artifact role, training cutoff, model
artifact checksum, prediction checksum, and manifest checksum are retained in
the forward record/manifest lineage. Target months are checked as issue month
plus the actual horizon.

## Classification

The same fixed thresholds are used for historical and forecast records:

| DRI | Category |
|---:|---|
| 0–20 | Very Low |
| >20–40 | Low |
| >40–60 | Moderate |
| >60–80 | High |
| >80–100 | Very High |

These are stable, interpretable prototype thresholds rather than percentile
calibration. They require review against operational policy and real-world
validation before resource allocation.

## Outputs and governance

The versioned output root is `data/processed/phase5_dri/`:

- `historical/`: full historical DRI and component datasets.
- `forecasts/`: combined and separate H1/H2/H3 DRI datasets.
- `summaries/`: county, monthly, and forecast summaries.
- `governance/`: quality report, component dictionary, provenance, and root
  `manifest.json` containing configuration, source checksums, output checksums,
  row counts, validation, weights, and thresholds.

All analytical datasets are Parquet and governance metadata is JSON. The
pipeline validates input checksums, schemas, county coverage, duplicate keys,
probability ranges, issue/target alignment, model lineage, output checksums,
and output row counts. It fails clearly for broken contracts.

## Execution and tests

From any working directory, use Windows PowerShell:

```powershell
& .\scripts\run_phase5_dri.ps1
```

The runner resolves the repository root from `$PSScriptRoot`, uses only
`.venv\Scripts\python.exe`, validates required upstream files, and propagates
Python failures. Focused tests are in `tests/test_phase5_dri.py`.

## Provenance and limitations

Phase 3 climate, IPC-like, and vulnerability records are synthetic prototype
observations. Phase 4 probabilities are synthetic-data model outputs. Results
demonstrate reproducible analytical integration, not real-world predictive
accuracy or official IPC status. Official IPC-CH integration remains an
upstream/source integration concern and must preserve the distinction from the
synthetic `ipc_like_phase` pathway. CHIRPS/ERA5 monitoring and the policymaker
dashboard remain available to the broader system and are not reimplemented here.

The DRI is a decision-support composite, not a replacement for county drought
assessment, IPC analysis, or scientific validation. Operational deployment
requires observed climate, official food-security information, stakeholder-
reviewed vulnerability data, calibration, and policy governance.