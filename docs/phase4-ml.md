# Phase 4 machine-learning workflow

Phase 4 trains and evaluates one shared county-level binary classifier using the committed synthetic Phase 3 feature store. Metrics and January 2027 predictions are synthetic-data demonstrations and do not establish real-world forecast accuracy.

## Run

From the repository root in Windows PowerShell:

```powershell
.\scripts\run_phase4_ml.ps1
```

The runner validates the Phase 3 manifest, configuration hashes, feature checksum, six-county coverage, monthly continuity, target alignment and SPI range flags before fitting. Outputs are written under `data/processed/phase4/`.

## Contract and leakage controls

`config/phase4_ml.json` is the versioned contract. Its positive predictor allowlist contains historical lags, backward-looking rolling features and seasonal encodings only. Target, target date, contemporaneous status/monitoring fields, identifiers and provenance are excluded. The target is `target_drought_next_month`. Six December 2026 rows are retained for inference but excluded from supervised training.

Missing values remain explicit until a scikit-learn pipeline fits median imputation and missingness indicators on training rows only. No zero fill or future-derived imputation is used. SPI values outside [-4, 4] are reported and are not clipped or dropped.

## Evaluation

- Training: January 1981–December 2015, 2,520 labelled rows.
- Validation: January 2016–December 2020, 360 labelled rows.
- Held-out test: January 2021–November 2026, 426 labelled rows.
- All six counties are represented in every split.

The majority-class baseline prevalence is fitted once from training labels and held fixed across validation and held-out test evaluation; current-status persistence is also reported. These baselines are compared with Logistic Regression, Random Forest and HistGradientBoosting. Model selection uses validation average precision; threshold selection uses validation F1; the test period is not used for selection. Pooled and county-level metrics are in `reports/metrics.json`. Permutation importance is in `reports/permutation_importance.csv`.

The persisted preprocessing/model pipeline is `models/final_model.joblib`; `manifest.json` records source feature and manifest hashes, Phase 4 config hash, predictor policy, artifact metadata, split windows and the known Phase 3 version discrepancy (`1.0.0` in config versus `1.1.0` in code/manifest).

## Predictions

`predictions/latest_predictions.parquet` contains six predictions from December 2026 feature rows for forecast month January 2027. These are model outputs, not observed outcomes. Phase 5 may consume this file; Phase 4 does not calculate a Drought Risk Index.