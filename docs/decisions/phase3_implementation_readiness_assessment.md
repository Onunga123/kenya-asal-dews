# Phase 3 Implementation Readiness Assessment — Synthetic-First Data Foundation

**Project:** Kenya ASAL Drought Early Warning and Decision Support System (DEWS)  
**Assessment date:** 14 December 2026  
**Assessment mode:** repository-grounded planning review; Phase 3 implementation was not performed  
**Repository reviewed:** `master` at `55843d9` (`Complete Phase 1 and Phase 2 DEWS data foundation`)  
**Permitted change:** this assessment document only

## 1. Executive decision and readiness verdict

### Decision

**APPROVE PHASE 3 DESIGN AND IMPLEMENTATION PREPARATION — DO NOT CLAIM PHASE 3 IMPLEMENTED.**

The synthetic-first design is implementable in the current repository and is the fastest credible route to a working prototype. Incomplete real coverage is **not** a Phase 3 implementation blocker. The implementation must use a new, shared, deterministic county-month generator as the primary demonstration pathway, while preserving all existing real and synthetic Phase 1/2 artifacts unchanged.

The repository is **not currently Phase 3-ready by execution evidence**: the master panel, indicators, labels, feature store, dictionary, derived provenance, Phase 3 validation, leakage test, agreement report, and Phase 3 runner do not yet exist. That is an implementation gap, not a reason to wait for complete official data.

### What this assessment does and does not establish

| Claim | Assessment |
|---|---|
| A functional prototype can be built | **Yes, after the planned implementation** |
| Synthetic data can demonstrate the pipeline | **Yes, if explicitly labelled and generated coherently** |
| Synthetic model performance proves real forecasting accuracy | **No** |
| Independent scientific validation is required before Phase 3 | **No** |
| Official six-county historical coverage is currently available | **No** |
| Operational deployment is ready | **No** |
| Phase 4 model training is included here | **No** |

The acceptance gate for this document is therefore: **design approved for implementation, execution evidence pending**. T-30–T-46 remain unexecuted until the implementation is authorised and completed.

## 2. Governing project objective and scope

The prototype must demonstrate reproducible county-level drought monitoring, historical analysis, rainfall/climate indicators, vulnerability and exposure context, drought-state classification, forward-looking risk preparation, interpretable outputs, and decision-support information for policymakers in Turkana, Marsabit, Mandera, Wajir, Garissa, and Isiolo.

Phase 3 includes the analytical data foundation only:

* deterministic synthetic generation and source-aware ingestion;
* the six-county master county-month panel;
* SPI-1/3/6, anomalies, percent-of-normal, rolling indicators and labels;
* leakage-safe features, feature store and feature dictionary;
* provenance, quality reports, reproducibility and storage reload checks;
* CHIRPS-versus-NDMA comparison when real overlap exists, plus a separate synthetic diagnostic;
* a Windows PowerShell runner and runbook.

Phase 3 excludes model training, model selection/tuning, final forecast evaluation, Drought Risk Index weights/scoring, final policymaker UI, and new external data acquisition. Phase 4, 5, and 6 must not be started as part of this work.

## 3. Repository and Phase 1/2 baseline

### 3.1 Repository state verified

Read-only inspection found:

* branch `master`, `HEAD` and `origin/master` at `55843d9`;
* three pre-existing untracked files: `_recon_ipc.py`, `_recon_ipc2.py`, `_recon_ipc3.py`;
* `config/settings.py` defines the six target names in one list;
* the current warehouse schema is DuckDB schema version 4, with Parquet used for artifacts;
* the Phase 2 PowerShell runner stops after schema/contracts, synthetic pathways, bulletin audit, and admin-panel quality audit.

The assessment does not rely on prior reports alone; the current source files and declarations were inspected.

### 3.2 Existing implementation and data evidence

| Area | Actual repository evidence | Classification | Phase 3 consequence |
|---|---|---|---|
| County registry | `config/settings.py`, `config/admin_mapping.csv`, `county` table | Existing; six target IDs resolve as `KE-43` Turkana, `KE-25` Marsabit, `KE-24` Mandera, `KE-46` Wajir, `KE-07` Garissa, `KE-09` Isiolo | Reuse one registry and assert exact six-ID set |
| Boundaries | `county`/`sub_county`, boundary modules and tests; 47/290 persisted | Existing Phase 1 | ADM1-only panel; reject subcounty drift |
| Real CHIRPS | `monthly_indicator`, ingestion/ADR evidence; 2024-01–2026-10 six-county partial coverage in current baseline | Real, partial | Preserve and report; never fill historical gaps with official claims |
| Real NDMA | `rainfall_observation`, bulletin audit; structured Turkana evidence and flags | Real, partial | Preserve values and flags; no invented non-Turkana official observations |
| Real IPC | `ipc_observation`, 212 rows across six counties and validity dates | Real, partial | Use actual labels only inside valid windows |
| ERA5 | `src/ingestion/era5_stub.py`; zero observations | Explicit source stub | Synthetic atmospheric-demand proxy works independently; ERA5 fields may be null |
| Vulnerability | six county rows after remediation; population available; water-distance null for five counties, 0.0 km for Marsabit | Real/supplied, partial | Retain reference year and null semantics; synthetic proxy is separate |
| Synthetic rainfall | `src/ingestion/synthetic_rainfall.py`; 1,944 rows, 2000–2026, six counties, fixed seed | Existing synthetic, isolated | Preserve; do not present as the Phase 3 unified generator |
| Synthetic NDMA | `src/ingestion/synthetic_ndma.py`; 216 rows, 2024–2026, six counties, intentional missing records | Existing synthetic, isolated | Preserve; its independent logic is not sufficient for the new latent process |
| Panel/indices/features | `build_admin_panel.py` only assembles the Phase 2 read-side panel; no Phase 3 index/label/feature builders | Not implemented | New Phase 3 artifacts required |
| Provenance | `dataset_source`, source flags, hashes and generator metadata exist for Phase 1/2 | Existing partial | Add immutable derived-artifact manifest |
| Tests | Historical Phase 1/2 suite reported 141 passed in remediation evidence | Existing regression evidence | Do not reclassify as T-30–T-46 |

### 3.3 PRD and specification baseline

The repository contains `docs/source/Turkana_DEWS_PRD_and_2Day_Implementation_Blueprint.docx`, the Developer Handoff, ADR-001 and its overlap addendum. The inventory records that the authoritative `Turkana_DEWS_PRD_v2.docx` was never supplied. The Blueprint is therefore the best available requirements evidence, not an invented substitute for PRD v2.

The Blueprint supports SPI-1/3/6, anomalies, lags, labels, feature dictionary, provenance and chronological tests. This assessment adds the explicit synthetic-first and six-county requirements supplied for this task. If PRD v2 later conflicts, its specific conflict must be recorded; it must not silently rewrite source or synthetic semantics.

## 4. Phase 2 gate assessment and outstanding limitations

**Phase 2 status: READY WITH DOCUMENTED LIMITATIONS for the prototype pathway.**

Phase 2 is not a complete real-observation foundation, but that is no longer the Phase 3 gate. It provides stable IDs, preserved sources, real/synthetic separation, provenance conventions, and a working six-county synthetic starting point. The remaining limitations are:

1. official historical CHIRPS is not the complete six-county source in the current warehouse;
2. structured official NDMA is not complete outside Turkana;
3. ERA5 is a deliberate stub;
4. water-distance evidence is incomplete;
5. existing synthetic rainfall and synthetic NDMA are separate demonstrations rather than one coherent generative process;
6. the Phase 3 analytical contract is absent.

The first five are reported limitations, not reasons to fabricate real data. The sixth is the actual Phase 3 work.

## 5. Synthetic-first architecture decision

### 5.1 Decision

Build one configurable pipeline with a synthetic-first input mode:

```text
verified six-county registry
        ↓
shared county/month latent generator
        ↓
synthetic source tables (rainfall, climate, water, vulnerability, monitoring, labels)
        ↓
master county-month panel
        ↓
SPI/anomalies/rolling indicators and leakage-safe features
        ↓
Parquet feature store + feature dictionary + validation/provenance reports
```

Real observations remain separate inputs. The synthetic build must run with no additional real data and must not overwrite or masquerade as real tables.

### 5.2 Required source classifications

Every source and output uses one of `REAL`, `SYNTHETIC`, `COMPUTED`, `SUPPLIED`, or `CACHE`. The source field describes the data lineage, not merely the file location. A computed SPI derived from synthetic rainfall is `COMPUTED` with `input_source_classification=SYNTHETIC`; it is not an official SPI observation. Verified reusable outputs may additionally carry `CACHE` as an artifact status without changing the underlying source class.

## 6. Real-data preservation and integration strategy

The Phase 3 implementation must:

* read real Phase 1/2 tables and files without updating, deleting, relabelling, or replacing them;
* snapshot hashes, row counts, schema and key counts before the run and compare them after the run;
* write synthetic source tables under distinct dataset IDs and artifact paths;
* retain real IPC rows unchanged and process actual validity dates separately from synthetic IPC-like records;
* retain real NDMA quality flags, including the August 2025 dekad mismatch; never force agreement;
* keep real and synthetic rainfall/climate columns distinct, with explicit selection in the build configuration;
* use partial real data for calibration/plausibility reports only when its period and source identity are recorded;
* tolerate absent ERA5 and incomplete real water-distance coverage without zero filling.

No official NDMA, IPC, CHIRPS, ERA5, WorldPop or WPdx claim may be made for a generated value.

## 7. Six-county registry and coverage requirements

The verified registry is the only source of county iteration. The expected set is exactly:

| County | `admin_id` |
|---|---|
| Turkana | `KE-43` |
| Marsabit | `KE-25` |
| Mandera | `KE-24` |
| Wajir | `KE-46` |
| Garissa | `KE-07` |
| Isiolo | `KE-09` |

The registry must contain stable name, ADM1 level, source/reference metadata, and synthetic parameter profile. The build fails if an expected county is missing, duplicated, renamed into an ADM2 record, or joined to a non-target county. Every report must include all six counties, including rows with `UNAVAILABLE_FROM_SOURCE`, intentional nulls, or synthetic values.

## 8. Synthetic generation design

### 8.1 Design principles

Use a transparent statistical generator, not a climate simulator. One seeded generator should create all related variables from shared latent processes. The same county-month key must connect rainfall, atmospheric demand, water deficit, drought state, monitoring observations and labels.

Recommended implementation: NumPy/Pandas, a small versioned Python configuration, and standard math. A single global seed plus deterministic county-specific child seeds is sufficient. Never use an unseeded global RNG.

### 8.2 Generation stages

1. **Registry/configuration:** load the exact six IDs and versioned county profiles.
2. **Seasonal rainfall:** generate monthly rainfall from a positive distribution whose mean follows two rainy seasons and county climatology. Add a shared interannual factor, county noise, and persistent episode shocks. Record both generated rainfall and the parameters used.
3. **Atmospheric-demand stress:** generate temperature/VPD-like proxy with seasonal cycle, county baseline, shared year factor and AR(1)-style persistence. It is a proxy, not ERA5.
4. **Water availability/deficit:** update a bounded storage or deficit state using rainfall input, evaporative stress, runoff/recharge loss, and gradual recovery. Keep rainfall and water variables correlated but not identical.
5. **Latent drought state:** update a continuous severity state from deficit, atmospheric stress, persistence and recovery. Convert it to ordered latent states only after the continuous process is generated.
6. **Vulnerability/exposure:** generate county-level static synthetic profiles from explicit parameters and optionally join real static reference values in a separate mode. Include population exposure, water-access proxy, livelihood sensitivity and recovery rate; retain reference year/provenance for static fields.
7. **Monitoring observations:** observe latent state through noisy, biased proxies for NDMA-like vegetation/water/livelihood/pressure indicators and ERA5-like climate fields. Add configured missingness, never silent row loss.
8. **Labels/targets:** derive noisy observed synthetic drought labels from latent severity plus vulnerability influence, not from one predictor. Generate a future target column by shifting the observed label/state after all source rows exist.
9. **Indicators/features:** calculate all derived values in the analytical stage, not inside the source generator, so independent recomputation is possible.

### 8.3 Plausibility and non-triviality constraints

The generator must test that:

* rainfall is non-negative, seasonal, county-distinguishable and not constant;
* drought episodes have onset, persistence and recovery, rather than independent monthly labels;
* all counties receive multiple drought and non-drought episodes without forced class balancing;
* monitoring values have noise and bounded missingness;
* label-to-predictor relationships are useful but imperfect;
* no label is a direct copy of rainfall, SPI or one feature;
* cross-variable signs are plausible (deficit/stress increase drought severity; rainfall supports recovery);
* changing the seed changes generated values while repeating the same seed reproduces them exactly.

## 9. County-specific parameter strategy

The generator must use one profile table, not six code paths. Profiles should contain named parameters such as annual rainfall mean, seasonal weights, rainfall dispersion, atmospheric-demand baseline, drought transition tendency, deficit persistence, recharge/recovery rate, water vulnerability, exposure, and observation missingness.

Existing real evidence and project references may establish ranges, but the existing synthetic rainfall constants are explicitly labelled assumptions and must not be promoted to official statistics. Where evidence is absent, the configuration must say `synthetic_assumption` and provide rationale/range. County differences should be expressed through the joint profile and shared shocks, not arbitrary unrelated multipliers.

Expected qualitative distinctions are: Turkana/Marsabit lower rainfall and higher stress vulnerability; Wajir/Mandera greater dry-spell persistence; Garissa/Isiolo different rainfall/recovery/exposure profiles. Exact numeric values are assumptions until calibrated against approved reference evidence.

## 10. Historical coverage recommendation

### Recommendation: synthetic January 1981 through December 2026

The requested period is appropriate for the **synthetic demonstration dataset** because it provides 552 monthly observations per county and 3,312 master-panel rows, 46 years of seasonality, interannual variation, and enough persistent episodes for chronological evaluation. It is computationally small and compatible with SPI-1/3/6.

This does **not** claim that official CHIRPS, NDMA or ERA5 observations cover that period in the current repository. For synthetic rows, 1981–2026 is a generated reference period. Real-source reports retain their actual coverage, currently including CHIRPS through 2026-10 in the inspected Phase 2 pathway.

Use December 2026 as a synthetic feature month; a one-month-ahead target is valid only through November 2026 unless an explicit 2027 synthetic target month is generated. The build should therefore write a `target_available` flag and exclude rows without a future target from training-ready output. If owner policy requires only completed observed months, the same generator can be configured to stop at 2026-10; this is not a blocker.

The panel must have exactly six × 552 rows in the complete synthetic mode. Intentional field missingness is allowed and reported; missing county-month keys are not.

## 11. Latent drought-state and label-generation design

### 11.1 Latent process

Let `deficit[t]` be a bounded state updated from rainfall below the county-seasonal expectation and atmospheric-demand stress. Deficit increases when rainfall is insufficient, persists with an explicit decay factor, and recovers gradually when rainfall and water availability improve. Let `severity[t]` be a clipped weighted combination of current deficit, lagged severity, atmospheric stress, water availability and county recovery parameters.

Map severity to latent ordered states such as `normal`, `watch`, `alert`, and `alarm` using fixed, versioned synthetic thresholds. Thresholds are synthetic configuration, not NDMA thresholds.

### 11.2 Observed synthetic monitoring label

Create `synthetic_observed_label` from latent severity plus a small vulnerability effect and ordinal observation noise. The label is an observation of the latent process, not a copied predictor. Retain `latent_state`, `latent_severity`, `observed_label`, `label_noise_seed`, and `label_generation_method` in synthetic provenance.

Create a binary demonstration label (`drought_binary = 1` for alert/alarm, otherwise `0`) and an ordinal severity label. The binary label is the recommended Phase 4 starter target; the ordinal label is useful for interpretation but should not create a second modelling programme.

### 11.3 Actual and synthetic IPC labels

Actual IPC labels are a separate `label_scheme=ipc_actual` output and are populated only for months intersecting each observation’s `[from_date, to_date]`. Outside that interval the value is null, not zero. Missing IPC is not non-drought and is never inferred from rainfall or NDMA.

Synthetic IPC-like records are `label_scheme=ipc_synthetic`, carry `source_status=SYNTHETIC`, and never enter the actual IPC table. Their generator logic is documented as an observation model from latent severity plus vulnerability, not as a reconstruction of an official IPC assessment.

## 12. Master county-month panel schema

Grain is exactly `(admin_id, year, month)` with `admin_level='adm1'`. The synthetic complete panel has 3,312 rows; one row per key and no subcounty rows.

Minimum column groups:

* keys: `admin_id`, `county_name`, `admin_level`, `year`, `month`, `period`;
* source rainfall: `synthetic_rainfall_mm`, `real_chirps_mm`, `real_ndma_mm`, source IDs and availability flags;
* climate: synthetic temperature/VPD proxy, real ERA5 fields where available, source/availability flags;
* water and monitoring: latent deficit/state (synthetic-only), water proxy, synthetic NDMA-like fields, actual NDMA fields kept separate;
* vulnerability/exposure: value, unit, reference year, source classification and missingness reason;
* labels: actual IPC label, synthetic IPC-like label, synthetic observed drought label, future target and availability flags;
* provenance: artifact/source IDs, generator version, seed/config ID, and row-level source status where needed.

`master_panel.parquet` is a derived artifact. It must not overwrite `monthly_indicator` or any Phase 1/2 table.

## 13. SPI and rainfall-indicator methodology

### 13.1 SPI

Compute SPI independently for each county and calendar month from the selected rainfall series. Aggregate rainfall over 1, 3, and 6 months, fit only on the configured calibration rows, estimate the zero-rain probability, fit a Gamma distribution to positive values, transform the mixed CDF through the standard normal inverse CDF, and preserve null/reason codes when insufficient.

Use a stable in-house implementation using NumPy and SciPy where available for `ndtr/ndtri` or equivalent. The formula, estimator, SciPy version (if used), calibration period, valid-count rule and parameters are written to provenance. Do not silently substitute a different distribution.

### 13.2 Rainfall indicators

For each county retain separate source-specific fields: rainfall, calendar-month normal, anomaly in mm, percent of normal, rolling totals/means, and source flags. For synthetic rainfall, the generated reference climatology is the normal; it is not CHIRPS or NDMA normal. For real CHIRPS use the documented configured baseline only where sufficient rows exist. For NDMA retain reported LTA separately and do not merge it into CHIRPS statistics.

`percent_of_normal = rainfall / normal` when normal is positive. Report it as a ratio (unitless) and optionally a percentage display; do not mix 0–1 and 0–100 conventions.

## 14. Feature-engineering and leakage-prevention design

Recommended defaults, all configurable:

| Parameter | Default |
|---|---|
| rainfall lags | 1, 2, 3, 6, 12 months |
| SPI lags | 1, 3, 6 months |
| rolling windows | 1, 3, 6, 12 months |
| rolling `min_periods` | equal to window for full indicators |
| cumulative deficit | 3 and 6 months, state-aware |
| seasonality | month sine/cosine plus long/short-rain season flags |
| static feature policy | repeat with reference year and source metadata |
| missing values | preserve null and add availability/missingness indicators; no unrecorded zero fill |

Sort within county before every shift/window. A feature at time `t` can use values at or before `t` only. Future rainfall, SPI, monitoring values and labels must not enter predictors. The one-month target is `drought_binary(t+1)` (or the configured ordinal equivalent), and the row at `t` stores only the target value from the future label column, never future predictors.

## 15. Prediction target and forecast horizon recommendation

Recommend **one-month-ahead binary drought status** as the first Phase 4 target:

```text
features available through county-month t  →  drought_binary at t+1
```

It is simple, policy-intelligible, compatible with a few thousand rows, and tests genuine temporal prediction. Retain the ordinal future severity as an optional prepared column, but do not require a multi-horizon model in Phase 4. No Phase 4 model is implemented here. Performance on synthetic targets must be reported only as synthetic-data performance.

## 16. Feature-store and feature-dictionary design

Use `data/features/phase3_feature_store.parquet` (or the approved versioned equivalent) as the reloadable model-ready artifact. Use `data/processed/phase3/` for derived panel, labels, indicators, reports and manifests. Keep DuckDB for existing source/lookup compatibility and small provenance/registry records; do not introduce a new database.

The feature store key is `(admin_id, year, month)`, with a schema version and deterministic column order. It contains features, target/availability flags, source classifications and provenance references, but not model predictions.

Generate `docs/data/phase3_feature_dictionary.csv` or the agreed documentation path from the emitted schema and validate it in the same run. Each row must include: name, description, unit, dtype, source/generation method, real/synthetic/computed status, temporal availability, lag/window, minimum periods, missingness behavior, reference year, prediction-time availability, and limitations. The dictionary must exactly match the store’s columns; no prospective-only fields.

## 17. Provenance and reproducibility

Every derived artifact receives a manifest record containing artifact ID/path, output hash, row count, schema hash, input artifact IDs/paths and hashes, source classifications, configuration hash, parameters, random seed, generator version, code version/commit, county/time coverage, transformation, and UTC run timestamp.

Timestamps are metadata only. Deterministic data and report content must not change because the run timestamp changed; if a timestamp is embedded in a file, exclude it from the content hash or place it in a separate manifest. A repeat run with unchanged inputs/config must produce identical sorted data and identical deterministic report content.

## 18. Data quality and validation strategy

Mandatory checks:

* exact six-county set and ADM1-only IDs at every stage;
* expected monthly grid and duplicate-key rejection;
* valid year/month, finite numeric values, rainfall non-negativity and plausible configured ranges;
* rainfall/anomaly/normal consistency and rolling-window recomputation;
* SPI fit validity, sufficient records, finite values, and configured flagging rather than silent clipping;
* label values, actual IPC validity windows, synthetic provenance and future-target availability;
* no future feature dependencies and no cross-county windows;
* complete provenance for every artifact and source field;
* deterministic generation, Parquet reload, schema/dictionary equality and protected-source hashes;
* synthetic plausibility: seasonality, county variation, persistence, episode counts, recovery, missingness and non-perfect relationships.

The test data must include deliberate corrupted fixtures: a missing county, a missing month, duplicate key, ADM2 row, negative rainfall, invalid SPI, inconsistent anomaly, invalid label, IPC value outside its validity window, missing provenance, future-feature mutation, non-deterministic seed/config, and corrupted Parquet/hash. Each fixture must assert that the intended rule fails and identify the rule ID.

## 19. CHIRPS-versus-NDMA comparison strategy

The real comparison report is computed only from actual overlapping real observations with compatible units and periods. Each of the six counties gets a status row:

| Situation | Report status |
|---|---|
| valid real overlap | county, period, count, Pearson correlation when statistically meaningful, MAE, missingness and flags |
| no official overlap | `UNAVAILABLE_FROM_SOURCE`; no invented statistic |
| insufficient overlap | `INSUFFICIENT_EVIDENCE`; count and reason |
| quality conflict | retain source flag and explain impact; do not force agreement |

The existing ADR-001 overlap approach remains the real-source reference where its validation-only official CHIRPS files and real NDMA data exist. Synthetic rainfall versus synthetic NDMA-like values are reported in a separate `synthetic_consistency_report`; they must never be merged into the real agreement result or used as evidence of CHIRPS-NDMA agreement.

## 20. Storage decision R1

Recommend **no new database and no replacement of the Phase 2 schema**:

* preserve raw/supplied real files and existing DuckDB source tables;
* preserve existing `synthetic_rainfall` and `synthetic_ndma` tables/artifacts;
* add a versioned Phase 3 derived directory with Parquet panel, indicators, labels, feature store, dictionary, reports and manifest;
* optionally add narrowly scoped derived DuckDB tables only if an existing application reader needs them, with explicit migration and immutability tests;
* never populate Phase 2 source tables merely for convenience;
* use atomic temporary-file then rename writes and a verified-output cache keyed by input/config hashes.

This is compatible with DuckDB, Pandas and PyArrow already used by the repository and avoids a new service, database or dependency.

## 21. Technical decisions D3-1 through D3-6

These are recommended defaults for implementation, not claims that the outputs already exist.

| Decision | Recommendation | Rationale/behaviour |
|---|---|---|
| D3-1 SPI distribution/estimator | Gamma with calendar-month fitting, explicit zero mass, normal inverse transform; in-house auditable code with independent spot checks | Transparent, matches project direction, avoids an external SPI package; record SciPy use/version if used |
| D3-2 calibration period | 1981-01–2020-12 for the synthetic reference climatology; fit each calendar month from valid aggregated synthetic rows in that period | Stable fixed baseline and separation from 2021–2026 evaluation; real-source mode records its own available baseline and never fabricates history |
| D3-3 minimum record length | At least 20 valid values for each county/calendar-month fit; otherwise null plus `insufficient_spi_history` | 10 is too weak for a credible demonstration; synthetic 1981–2020 provides 20 observations per month |
| D3-4 long-term normal | Separate `synthetic_normal`, `chirps_normal`, and `ndma_lta`; synthetic normal is generated climatology, CHIRPS/NDMA are never conflated | Prevents source misrepresentation and preserves source-specific evidence |
| D3-5 features | lags 1/2/3/6/12; rolling 1/3/6/12 with full-window minimum; month sin/cos and explicit season flags; config in JSON/Python, not required YAML | Practical, leakage-safe and compatible with small data; missingness remains explicit |
| D3-6 labels | Binary synthetic drought target plus retained ordinal severity; actual IPC binary separately, null outside valid periods | Smallest useful Phase 4 contract; avoids unnecessary target complexity and false IPC inference |

No owner decision is required to begin with these defaults unless the owner wants different semantics. A change must increment the configuration/version and invalidate derived caches.

## 22. Dependency assessment

`requirements.txt` declares Pandas, NumPy, PyArrow, DuckDB and PyYAML; it does not declare SciPy, although the current environment imports NumPy, Pandas, SciPy, PyArrow, DuckDB and SQLAlchemy successfully. `import yaml` currently fails in the environment despite the declaration. No dependency was installed, upgraded, removed or modified for this assessment.

Implementation should avoid requiring PyYAML: use a checked-in Python/JSON configuration and standard library JSON/hash functionality. Use NumPy/Pandas/PyArrow/DuckDB already present. SciPy may be avoided for the core Gamma/CDF implementation or used only if separately declared/approved; do not add an external SPI library. Existing database dependencies are sufficient. If a clean environment later proves SciPy necessary, record a separate dependency decision before changing requirements.

## 23. Exact file-level implementation plan

The following is proposed work, not existing functionality.

| File | Action and purpose | Expected output/tests |
|---|---|---|
| `config/phase3_synthetic.json` | **Create:** seed, 1981–2026 period, six profiles, episodes, noise/missingness and label parameters | Config schema/hash; all six profiles present |
| `config/phase3_analysis.json` | **Create:** SPI, normals, windows, lags, target horizon and status rules | Configuration validation and recorded hash |
| `src/ingestion/synthetic_phase3.py` | **Create:** unified shared latent generator; never edit old generators in place | Source Parquets/frames, deterministic seed and plausibility tests |
| `src/preprocessing/build_phase3_panel.py` | **Create:** expected six-county grid, source-aware joins, labels and availability flags | 3,312-row synthetic panel; grid/ID tests |
| `src/preprocessing/compute_phase3_indices.py` | **Create:** SPI/anomaly/normal/rolling calculations | Independent recomputation and SPI spot checks |
| `src/preprocessing/build_phase3_labels.py` | **Create:** actual IPC validity-window labels and synthetic label pathway | T-36 fixtures and coverage report |
| `src/preprocessing/build_phase3_features.py` | **Create:** chronological lags/windows/target | Feature store and truncation test |
| `src/preprocessing/phase3_validation.py` | **Create/extend:** rule registry, corrupted fixtures, six-county reports | Mandatory failure tests and quality report |
| `src/provenance/phase3_manifest.py` | **Create:** input/output hashes, config/code/seed manifest | Deterministic manifest and immutability evidence |
| `tests/test_phase3_*.py` | **Create:** T-30–T-46 executable tests and fixtures | One evidence artifact per test |
| `scripts/run_phase3.ps1` or approved extension of `scripts/run_pipeline.ps1` | **Create/modify only after approval:** one-command Windows runner, cache and non-zero failure | Initial, repeat and corrupted-run evidence |
| `docs/phase3-runbook.md` | **Create:** exact command, outputs, modes, limitations and recovery | Reproducible operator instructions |
| `docs/data/phase3_feature_dictionary.csv` | **Create by build:** exact emitted schema dictionary | T-40 conformance |
| `data/processed/phase3/`, `data/features/` | **Create at execution:** derived outputs only | No source overwrite; reloadable artifacts |

Phase 1/2 modules, raw files, source tables, existing synthetic artifacts and `_recon_ipc*.py` remain protected.

## 24. Ordered implementation sequence

1. Verify registry/configuration and snapshot Phase 1/2 hashes; test all six IDs.
2. Implement and unit-test the unified deterministic generator.
3. Generate rainfall, atmospheric demand, water deficit, vulnerability, latent state, monitoring observations and synthetic labels.
4. Write isolated synthetic source artifacts with source classification and provenance.
5. Build the complete master panel from the expected six-county grid.
6. Calculate SPI-1/3/6, source-specific normals, anomalies, percent-normal and rolling indicators.
7. Build actual IPC validity-window labels and separate synthetic IPC-like labels.
8. Build leakage-safe features and the one-month future target.
9. Emit and validate the exact feature dictionary and Parquet feature store.
10. Add quality, plausibility, corrupted-fixture, leakage, reload and source-immutability checks.
11. Add real CHIRPS-NDMA and separate synthetic consistency diagnostics.
12. Add derived-artifact manifests, deterministic repeat checks and cache reuse.
13. Add the PowerShell runner and runbook; fail non-zero on mandatory checks.
14. Execute T-30–T-46 and retain logs, hashes, reports and fixture results.
15. Rerun Phase 1/2 regression and confirm source immutability before Phase 3 sign-off.

## 25. Complete six-county output matrix

The **actual current status** column is repository evidence at assessment time; the county cells show the required actual status for every county. The **expected Phase 3 state** column is a proposed acceptance condition, not an implemented result.

| Major output | Actual current status | Turkana | Marsabit | Mandera | Wajir | Garissa | Isiolo | Expected Phase 3 state |
|---|---|---|---|---|---|---|---|---|
| registry/admin ID | Existing verified registry; six IDs available | KE-43 | KE-25 | KE-24 | KE-46 | KE-07 | KE-09 | exactly one ADM1 row each |
| synthetic source tables | Existing isolated rainfall/NDMA demonstrations; unified Phase 3 source absent | partial existing | partial existing | partial existing | partial existing | partial existing | partial existing | complete configured period |
| master panel | Phase 3 panel absent; Phase 2 panel is limited real-source read-side output | not computed | not computed | not computed | not computed | not computed | not computed | 552 rows each in 1981–2026 mode |
| SPI-1/3/6 | Not implemented | not computed | not computed | not computed | not computed | not computed | not computed | computed or reasoned null per key |
| anomalies/normals/rolling | Not implemented; placeholder fields remain in Phase 2 schema | not computed | not computed | not computed | not computed | not computed | not computed | source-specific and reproducible |
| synthetic monitoring/labels | Synthetic NDMA exists for six counties; coherent latent labels absent | existing partial | existing partial | existing partial | existing partial | existing partial | existing partial | synthetic provenance on every record |
| actual IPC labels | 212 IPC observations exist; validity-window expansion absent | observations only | observations only | observations only | observations only | observations only | observations only | null outside actual validity |
| feature store/target | Not implemented | not computed | not computed | not computed | not computed | not computed | not computed | one key per county-month; no future inputs |
| validation/coverage | Phase 3 reports/tests absent; Phase 1/2 checks exist | not computed | not computed | not computed | not computed | not computed | not computed | explicit pass/status row |
| provenance/reproducibility | Source provenance exists; derived manifest absent | source-only | source-only | source-only | source-only | source-only | source-only | inputs/config/hash/seed/version |
| CHIRPS-NDMA report | No required six-county Phase 3 report; real NDMA structured evidence is Turkana-limited | real overlap/status to assess | unavailable/insufficient status | unavailable/insufficient status | unavailable/insufficient status | unavailable/insufficient status | unavailable/insufficient status | real overlap or explicit unavailable |

## 26. T-30 through T-46 acceptance mapping

All tests below are **planned and currently unexecuted**. Existing Phase 1/2 tests are not counted as passes.

| Test | What is tested | Fixture/dataset and counties | Execution/expected evidence |
|---|---|---|---|
| T-30 | End-to-end Phase 3 build | Full synthetic 1981–2026, all six | PowerShell runner exits 0; panel/store/reports/manifests exist |
| T-31 | Six-county alignment/no drift | Registry plus every stage, all six | Exact set equality and before/after source hashes |
| T-32 | Independent SPI spot checks | ≥20 county/month/window values, multiple counties | Independent calculation agrees within documented tolerance |
| T-33 | County/month completeness | Clean full panel and missing-month fixture, all six | 552 rows/county clean; missing key fails |
| T-34 | Anomaly/rolling recomputation | Clean panel plus hand-calculated windows, all six | Recomputed values and early nulls agree |
| T-35 | Temporal leakage truncation | Full and cutoff-truncated builds, all six | Historical features/indicators identical through cutoff |
| T-36 | IPC/synthetic label correctness | Actual validity-window rows and synthetic labels, all six | Actual null outside windows; synthetic never classified actual |
| T-37 | Corrupted-fixture validation | Negative rainfall, duplicate, ADM2, invalid SPI/label/provenance | Each targeted rule fails with stable code |
| T-38 | Flags/source agreement | Real overlap where available plus synthetic-only diagnostic, all six statuses | Flags propagate; no invented real statistics |
| T-39 | Deterministic generation/outputs | Same config/seed twice, all six | Sorted content hashes match; changed seed differs |
| T-40 | Dictionary/schema conformance | Emitted feature store, all six columns | Exact names/types/order/metadata match |
| T-41 | Phase 4/5 downstream compatibility | Reloaded feature store and documented consumer contract | Key/target/source fields load without Phase 4 training |
| T-42 | Storage/reload integrity | Parquet panel/store and manifest | Reload preserves row count, dtypes, keys and hashes |
| T-43 | PowerShell/repeat execution | Initial, repeat, cache-hit and forced-failure runs | Correct exit codes, logs, reuse and no destructive write |
| T-44 | Phase 2 immutability | Hash/schema snapshot of all protected inputs | Before/after identical; evidence retained |
| T-45 | Missing ERA5/real-source tolerance | ERA5 stub and no-real-source synthetic mode, all six | Build succeeds with explicit null/status, no zero fill |
| T-46 | Phase 1/2 regression | Existing full test suite and protected source counts | Existing suite remains green; counts and flags unchanged |

Evidence must include command, environment, commit, config hash, output paths, result, and retained report/log. A file’s existence alone never marks a test complete.

## 27. Phase 1/2 protection and regression strategy

Before execution, record hashes/schema/key counts for raw files, `dataset_source`, `county`, `sub_county`, `monthly_indicator`, `rainfall_observation`, `ipc_observation`, `vulnerability_indicator`, existing synthetic tables and existing Parquets. Write all Phase 3 results elsewhere. After execution compare every protected item. Any mutation is a mandatory failure.

Do not call destructive migration as a side effect of a derived build. Do not rerun the existing Phase 2 runner as a substitute for Phase 3 acceptance if it can update quality flags. Run the existing `pytest -q` regression suite only after implementation, and preserve its output as T-46 evidence.

## 28. Risks, assumptions, and limitations

* Synthetic parameters are transparent assumptions, not official county statistics.
* Synthetic relationships can make a model look better or worse than reality; no synthetic score is real-world validation.
* 3,312 county-month rows support simple interpretable baselines, not high-capacity ML claims.
* Actual IPC is sparse and valid only in source windows; null is semantically important.
* ERA5 absence is tolerated, but atmospheric-demand proxy provenance must remain explicit.
* Current old synthetic generators are preserved but are not sufficient as the unified Phase 3 process.
* Missing PRD v2 limits formal requirements reconciliation; the supplied Blueprint/Handoff and this task govern the plan provisionally.
* Real CHIRPS-NDMA agreement may be unavailable for five counties; that is a source result, not a failed synthetic build.
* The environment lacks runtime PyYAML despite the declaration; the plan avoids depending on it.
* A run timestamp, dependency version or code commit can change provenance metadata; it must not change deterministic data content.

## 29. Final owner decisions required

Only these decisions genuinely require owner confirmation:

1. approve the provisional governing-document basis until PRD v2 is supplied or formally superseded;
2. approve the recommended synthetic period 1981-01–2026-12, or select the completed-month alternative through 2026-10;
3. approve the recommended one-month-ahead binary target as the Phase 4 starter contract;
4. confirm that the D3-1–D3-6 defaults and R1 Parquet-derived-storage arrangement may be implemented;
5. confirm whether the optional ordinal synthetic target should be emitted (it is not required for the first model).

Complete official coverage, ERA5 acquisition, an external SPI package, a new database, and independent scientific validation are not owner decisions needed to start the synthetic pathway.

## 30. Final implementation-readiness recommendation

The revised plan is **implementation-ready for Phase 3, subject to the limited owner confirmations in section 29**. The fastest credible route is to implement the single shared synthetic generator and analytical contract first, then attach real-source diagnostics without making them a prerequisite.

The correct post-implementation verdict will require T-30–T-46 execution evidence, six-county reports, source immutability proof, and Phase 1/2 regression results. Until then, Phase 3 must be described as **planned/not executed**, not complete. Phase 4 model training, Phase 5 DRI design, and Phase 6 UI work must wait for explicit approval.

## Appendix A — repository safety statement

This assessment revision changed only `docs/decisions/phase3_implementation_readiness_assessment.md`. No application code, source dataset, generated data artifact, dependency declaration, database schema, Phase 1/2 deliverable, Git history, branch state, or pipeline output was changed. The three pre-existing untracked IPC research scripts `_recon_ipc.py`, `_recon_ipc2.py`, and `_recon_ipc3.py` were not modified, renamed, deleted, staged, or committed.