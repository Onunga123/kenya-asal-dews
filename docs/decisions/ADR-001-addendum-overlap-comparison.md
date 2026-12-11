# ADR-001 Addendum: comparison-only official CHIRPS pull (R7, R8)

Extends `ADR-001-chirps-data-source.md` para 3/para 7. Does not replace it. Resolves R7 and R8 in principle; nothing in this addendum is implemented yet.

## Problem restated

As scoped in both documents, Route 1 (Baobabtech parquet) serves 2024-2026 and Route 2 (official CHC GeoTIFFs) serves 1981-2023. Those two windows share no month, so the overlap check that FR-003 and Handoff T1.3 require (>=3 months, <=10% relative difference or documented) has nothing to compare against as literally scoped.

## Resolution

Route 2''s downloader also fetches exactly the 12 official GeoTIFFs for calendar year 2024 (chirps-v3.0.2024.01.tif ... chirps-v3.0.2024.12.tif), confirmed live to exist in data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/africa/tifs/. This is comparison-only. It does not change:

- The production split. Route 1 (parquet) remains the sole production source for 2024-2026. Route 2 (official history) remains the sole production source for 1981-2023.
- The historical coverage strategy. No month changes which route produces its monthly_indicator row.

### How the separation is enforced, not just stated

| Concern | Mechanism |
|---|---|
| Storage | The 12 comparison-only files go to data/raw/chirps/overlap_validation/, a path distinct from data/raw/chirps/africa_monthly/ (1981-2023 production) and the cached parquet (production 2024-2026). |
| Aggregation | Same src/geospatial/zonal.py function, same pixel-centre rule, same explicit nodata=-9999, as production Route 2, so the comparison isolates "which source" as the only variable, not "which method." |
| Database | The 12 resulting county-months are written only to the comparison report, never to monthly_indicator. A new test (below) asserts this. |
| Provenance | Two separate dataset_source rows for 2024: one tagged role=production, route=baobabtech_parquet, one tagged role=validation_only, route=chc_official. Never merged into one row. |

## Comparison report

New output, data/processed/chirps_overlap_report.csv (and a copy under outputs/figures/ or outputs/exports/ once those exist), one row per county-month, with columns:

county, month, rainfall_mm_parquet, rainfall_mm_official, abs_diff_mm, relative_diff_pct, within_tolerance, note

- within_tolerance = relative_diff_pct <= 10.0, exactly as the Blueprint''s FR-003 acceptance criterion states (R8: settled, unchanged).
- abs_diff_mm = absolute value of (rainfall_mm_parquet minus rainfall_mm_official), added as a supplementary diagnostic only (R8), so a tiny absolute difference in a near-dry month is not misread as a severe discrepancy just because the percentage is large against a small base. It never overrides within_tolerance.
- note records the discrepancy explanation when within_tolerance is false, per FR-003''s "or the discrepancy is documented."

## Reproducibility

Each of the 12 files'' URL, HTTP ETag/Last-Modified and SHA-256 are written to the same data/raw/chirps/manifest.json structure ADR-001 para 5 already defines, tagged role: validation_only. Re-running the comparison re-downloads only if the ETag changes, same as production Route 2.

## New verification (added to the Phase 2A test plan, not run yet)

- test_chirps_overlap.py::test_validation_rows_never_in_production_table - asserts monthly_indicator has exactly 72 rows for 2024 (6 counties x 12 months), all sourced from the parquet dataset_source row, zero from the validation_only one.
- test_chirps_overlap.py::test_report_schema_and_tolerance - asserts the report has the six columns above and that within_tolerance is computed correctly against relative_diff_pct.

Both tests are written when src/geospatial/zonal.py and the comparison script exist (Phase 2A Step 3 onward), not now.