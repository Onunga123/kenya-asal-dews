# Phase 3 synthetic analytical foundation

Phase 3 uses one deterministic, county-aware synthetic pipeline for Turkana (KE-43), Marsabit (KE-25), Mandera (KE-24), Wajir (KE-46), Garissa (KE-07), and Isiolo (KE-09). It covers monthly January 1981 through December 2026: 552 records per county and 3,312 records total.

Run from the repository root:

```powershell
.\scripts\run_phase3_synthetic.ps1
```

The pipeline reads generator assumptions from `config/phase3_synthetic.json` and analytical contracts from `config/phase3_analysis.json`. It writes versioned Parquet artifacts only beneath `data/processed/phase3/synthetic_v1/`:

- `panel.parquet`: generated county-month observations.
- `indices.parquet`: computed rainfall deficits, SPI, water stress, and rainfall-PET balance.
- `features.parquet`: backward-looking lags/rolling features and `target_drought_next_month`.
- `county_summary.parquet`, `monthly_summary.parquet`, and `national_summary.parquet`.
- `episodes.parquet`: drought episode/class summaries.
- `quality_summary.parquet`: row, missingness, and duplicate-key checks.
- `manifest.json`: generator/analysis versions, both configuration hashes, seed, calibration period, validation checks, and SHA-256 output checksums.

The generator uses county-specific rainfall seasonality, temperature, vulnerability, exposure, and water-distance profiles; shared interannual variability; correlated wet/dry shocks; a persistent latent drought process with onset, persistence, recovery; and observation noise. It emits rainfall, anomaly/variability, temperature, PET proxy, water availability/distance, vulnerability/exposure, latent severity, drought labels, monitoring analogue, and IPC-like analogue fields. All generated records are explicitly `SYNTHETIC` and `official_observation=false`; they are not NDMA, IPC, CHIRPS, ERA5, or other official observations.

SPI uses an auditable Gamma estimator with an explicit zero-rainfall probability, fitted independently for every county and calendar month using only the 1981–2020 calibration period. Fits require at least 20 valid observations. Missing or invalid rainfall is excluded from a fit; the current generator emits finite non-negative rainfall.

The primary Phase 4 contract is `target_drought_next_month`. Feature lags and rolling windows are backward-looking, and the target is shifted one month ahead within county. The final month per county has no target. Synthetic outputs are engineering demonstration evidence, not real-world forecast accuracy or independent scientific validation.

Focused tests:

```powershell
python -m pytest tests/test_phase3_synthetic_pipeline.py -q
```
