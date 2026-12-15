# Phase 4 multi-horizon forecasting extension

This versioned, backward-compatible extension adds independently trained one-, two-, and three-month drought forecasts. It does not modify the accepted `src/phase4/pipeline.py`, `config/phase4_ml.json`, or `data/processed/phase4/` outputs.

## Run

From Windows PowerShell:

```powershell
.\scripts\run_phase4_multihorizon.ps1
```

The runner reads `data/processed/phase3/synthetic_v1/features.parquet`, validates the Phase 3 feature checksum and six-county contract, and writes only beneath `data/processed/phase4_multihorizon/`.

## Temporal contract

For issue month `t`, horizon `h` predicts the county's `drought_status` at calendar month `t+h`. Targets are constructed within county using calendar-month shifts, so county rows cannot cross during target construction. Terminal rows without a future target remain in the source table but are excluded from supervised fitting/evaluation: 6 rows for H1, 12 for H2, and 18 for H3.

Each horizon independently fits Logistic Regression, Random Forest, and HistGradientBoosting using the accepted Phase 4 predictor allowlist. Median imputation and missingness indicators are fitted on training rows only. Validation average precision selects the model and validation F1 selects its threshold; test labels are not used for either decision. Majority prevalence is fitted from training labels only, while persistence uses the issue-month status.

## Historical and latest forecasts

`predictions/historical_oos.parquet` contains fixed-origin out-of-sample predictions from January 2021 onward. Each horizon uses the model trained through December 2015, with no test labels used in fitting, selection, or thresholding. Expected counts are 426 (H1), 420 (H2), and 414 (H3), for 1,260 rows. These are genuine fixed-origin OOS predictions, not rolling-origin estimates.

Latest forecasts use development data through December 2020 and issue month December 2026:

| Horizon | Target month | Rows |
|---:|---|---:|
| H1 | January 2027 | 6 |
| H2 | February 2027 | 6 |
| H3 | March 2027 | 6 |

Each row retains county, issue/target month, horizon, probability, threshold, model ID, training cutoff, dataset ID, `SYNTHETIC` source classification, and synthetic provenance. These are synthetic-data demonstration forecasts, not official NDMA forecasts or independently validated real-world accuracy.

## Outputs

The output root contains:

- `models/horizon_{1,2,3}_model.joblib`: validation-selected models used for historical OOS predictions.
- `models/horizon_{1,2,3}_final_model.joblib`: models refit through the development period for latest forecasts.
- `predictions/historical_oos.parquet`: leakage-safe historical predictions.
- `predictions/latest_all_horizons.parquet`: 18 latest forecasts.
- `predictions/provenance.json`: source feature and synthetic provenance reference.
- `reports/metrics.json`: horizon/model/split metrics and baselines.
- `reports/split_report.json`: selected model, threshold, sample counts, and terminal-label counts.
- `reports/predictor_policy.json`: inherited accepted Phase 4 predictor policy.
- `manifest.json`: configuration, source, model/output checksums, counts, runtime, and warning.

The extension is version `1.0.0`. It preserves the original Phase 4 configuration, implementation, reports, model, predictions, and output root.