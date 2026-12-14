# Kenya ASAL DEWS — Comprehensive Phase 1/Phase 2 Integrity Audit

**Audit date:** 13 December 2026
**Branch:** `master`
**Mode:** read-only audit; no implementation remediation performed.

## A. Executive decision

**Overall: READY WITH WARNINGS for the current prototype demonstration.** The accumulated Phase 1/Phase 2 implementation is internally coherent for the covered prototype pathways, and the approved synthetic rainfall and synthetic NDMA pathways are complete under the agreed real-or-approved-synthetic policy. The system is not an operational service and has not undergone scientific validation.

- Phase 1 regression integrity: **PASS WITH WARNINGS**. No executable regression was found in the available evidence; several UI pages remain intentionally under development.
- Phase 2 implementation: **SUBSTANTIALLY COMPLETE WITH DOCUMENTED LIMITATIONS**.
- Approved synthetic rainfall: **COMPLETE**.
- Approved synthetic NDMA demonstration: **COMPLETE**.
- WorldPop/WPdx: **PARTIALLY COMPLETE**; contracts and integration code exist, but no licensed/checksummed supplied extract is persisted.
- No current defect blocks the demonstrated prototype path. Security findings below block production/unattended acquisition, not the preserved demonstration.
- No Phase 3, model training, forecasting, DRI computation, or scientific validation was started.

| Classification | Count | Pathways |
|---|---:|---|
| Complete | 4 | boundaries, IPC, synthetic rainfall, synthetic NDMA |
| Complete with documented limitation | 4 | CHIRPS Route 1, structured NDMA/bulletin evidence, ERA5 stub, admin panel |
| Partially complete | 1 | WorldPop/WPdx |
| Incomplete | 0 | no implemented pathway was found broken |
| Not verified | 1 | requested A–G/T-01–T-22 mapping; labels are absent |

## B. Exact repository state

At audit start, the repository was on `master` at `a43ab2c2c526322afc910d98a64cad681d51cd38` with a pre-existing dirty working tree. Modified tracked files included `.env.example`, `app.py`, `config/settings.py`, `pages/02_County.py`, `pages/06_Data.py`, `requirements.txt`, `scripts/run_pipeline.ps1`, `src/db.py`, `src/geospatial/__init__.py`, and `src/preprocessing/__init__.py`. Untracked files included the Phase 2 ingestion/geospatial/preprocessing modules, tests, decision records, `config/admin_mapping.csv`, and reconstruction scripts. Existing generated files included the DuckDB warehouse, Parquet outputs, NDMA audit evidence, logs, and original PDFs.

The audit used `git status`, `git diff`, read-only file inspection, read-only DuckDB access, Parquet reads, hashing, static inspection, and existing execution evidence. It did not stage, commit, push, fetch, pull, merge, rebase, switch branches, reset, clean, stash, install dependencies, modify `.env`, or rewrite existing files. The only file created by this audit is this report; all changes remain unstaged and uncommitted.

## C. Phase 1 integrity results

| Area | Evidence-based result |
|---|---|
| Administrative geography | **COMPLETE**: boundary implementation and evidence report 47 ADM1 and 290 ADM2 features, parent assignment for all ADM2, and six corridor counties. |
| County/sub-county persistence | **COMPLETE**: warehouse contains 47 counties and 290 sub-counties. |
| Mapping and zonal statistics | **COMPLETE at implementation/test level**: explicit identifiers, CRS/nodata checks, `all_touched=False`, valid-pixel counts, mapping tests and known-value raster tests. |
| Database structures | **COMPLETE** for implemented schema version 3. |
| Panel and quality processing | **COMPLETE WITH LIMITATION**: 204-row panel and explicit source-gap reporting; known NDMA conflict remains visible. |
| Application | **COMPLETE WITH LIMITATION** for a prototype shell; several pages are under development rather than a full operational dashboard. |
| Regression evidence | **PASS**: existing full suite reported 131 passed. |

The authoritative `Turkana_DEWS_PRD_v2.docx` referenced by the handoff is absent; `docs/decisions/document-inventory.md` records this. The repository also does not contain a complete literal Phase 1 acceptance matrix.

## D. Phase 2 data pathway results

| Source/pathway | Real or synthetic | Actual status | Persisted records | Tests/evidence | Prototype completion |
|---|---|---|---:|---|---|
| geoBoundaries KEN ADM1/ADM2 | Real | accepted boundary implementation | county 47; sub_county 290 | boundary tests, build log | COMPLETE |
| CHIRPS/Baobabtech Route 1 | Real | six-county 2024–2026 partial source | monthly_indicator 204 | CHIRPS tests, provenance, build log | COMPLETE WITH LIMITATION |
| Synthetic rainfall | Synthetic | deterministic six-county monthly fallback | synthetic_rainfall 1,944 | synthetic rainfall tests and persistence evidence | COMPLETE |
| Official CHC historical CHIRPS Route 2 | Real | live acceptance blocked by inaccessible host | no pre-2024 rows | ADR-001, build log, raster fixtures | not required to reject approved prototype fallback |
| Structured NDMA CSV/XLSX | Real | supplied structured Turkana observations | rainfall_observation 25 | NDMA ingestion tests and quality audit | COMPLETE WITH LIMITATION |
| NDMA bulletin documents | Real evidence | nine original PDFs verified; narrative remains evidence, not fabricated measurements | 9 PDFs; 455 page evidence rows | audit tests, manifests, SHA-256 | COMPLETE WITH LIMITATION |
| Official NDMA archive | Real | final stateful attempt could not establish complete historical retrieval | 180 slots: 9 verified, 1 confirmed 404, 170 unresolved | saved response, GUID/detail-link evidence, ledger | partial official evidence only |
| Synthetic NDMA | Synthetic | deterministic isolated Jan 2024–Dec 2026 fallback | synthetic_ndma 216 | synthetic NDMA tests, warehouse/export checks | COMPLETE |
| IPC authenticated integration | Real | cache, validation, mapping and persistence implemented | ipc_observation 212 | IPC tests and live acceptance evidence | COMPLETE |
| ERA5 | Approved stub | explicit STUB; zero observations by design | 0 | stub contract/source tests | COMPLETE WITH LIMITATION |
| WorldPop/WPdx | Approved real-source contract | PENDING; no supplied licensed/checksummed extract | no verified integrated rows | validator/catalog code and tests | PARTIALLY COMPLETE |
| Admin panel | Derived | panel assembled from persisted real sources | admin_panel.parquet 204 | panel tests and pipeline evidence | COMPLETE WITH LIMITATION |

Synthetic status is not official-source status. Synthetic values are illustrative and do not satisfy claims of official observation authenticity or scientific validation.

## E. Database and data integrity

Read-only DuckDB inspection of `data/processed/warehouse.duckdb` found schema version 3:

| Table | Rows | Table | Rows |
|---|---:|---|---:|
| county | 47 | sub_county | 290 |
| dataset_source | 129 | monthly_indicator | 204 |
| rainfall_observation | 25 | ipc_observation | 212 |
| vulnerability_indicator | 6 | synthetic_rainfall | 1,944 |
| synthetic_ndma | 216 | model_run | 0 |
| labels | 0 | forecast | 0 |
| drought_risk_index | 0 | | |

Zero model/forecast/DRI/labels rows are consistent with the Phase 2-only boundary.

- Real rainfall keys: 25 rows / 25 distinct natural keys.
- Monthly indicator keys: 204 / 204 distinct `(admin_id, year, month)` keys.
- IPC keys: 212 / 212 distinct `(analysis_id, area_id, period)` keys.
- Synthetic rainfall: 1,944 / 1,944 distinct IDs; six counties; 2000–2026; zero source-status or official-flag violations.
- Synthetic NDMA: 216 / 216 distinct IDs; six counties; 2024–2026; zero source-status or official-flag violations; six intentional incomplete records.
- Synthetic NDMA official URLs and archive GUIDs are NULL. Real table counts remain separate.
- The August 2025 NDMA quality conflict remains `dekad_sum_mismatch`: computed 27.78, stated 16.38, delta 11.4.

| Parquet artifact | Rows | SHA-256 |
|---|---:|---|
| `synthetic_ndma_demo.parquet` | 216 | `38efddc1bc53e6a2ee842f7158d530f57a29cd48a99d3451560185bf3d371ed0` |
| `synthetic_rainfall.parquet` | 1,944 | `f97c25e438dec3ebf9933a4039984c733456ebad8e6d0163b6d8d747630fcc02` |
| `admin_panel.parquet` | 204 | `e9a75312095f81d85f534e364b23dc326f7b8e8daf1c7fe4afe50dd82632aa88` |
| `synthetic_admin_panel.parquet` | 1,944 | `4444e8050a35bc7c2da122396f94a4fd91bdd66ec0d3451b36574f419f47cc1b` |

Dataset-source provenance includes `kenya_asal_synthetic_rainfall_v1` (1,944 rows, SHA-256 `ac7f804ce0d444067c7aec5b607b6795db198f49b5ee84d0e7d2da89f926c7af`) and `kenya_asal_synthetic_ndma_demo_v1` (216 rows, SHA-256 `9358e7ee7f781db126faa6d00c96072c7dcc58b7bc2f742e3e8ef886693f1586`), both `SYNTHETIC`.

## F. Geospatial and temporal integrity

Boundary evidence and persisted counts support 47 ADM1/290 ADM2 coverage. Mapping uses explicit identifiers and tested fallback behavior. Zonal code validates EPSG:4326, explicit nodata `-9999`, pixel-centre semantics, and valid-pixel counts. WorldPop integration, if files are supplied, checks single-band/nodata/100m resolution and uses equal-area EPSG:6933 for area and BallTree haversine distances; no live vulnerability artifact was available to validate scientifically.

Real monthly data is distinct from dekadal/monthly NDMA observations. Synthetic NDMA has all 36 months from 2024-01 to 2026-12, with six explicit incomplete records. The real data-through boundary remains 2026-10. No missing value was coerced to zero.

## G. Application integrity

- `app.py` displays the required synthetic NDMA warning and six-county scope.
- `pages/02_County.py` displays the warning; it remains an under-development shell.
- `pages/06_Data.py` reads only the isolated synthetic parquet, labels the demonstration, permits county selection, handles a missing artifact with an explicit message, and exports through `synthetic_ndma.export_csv()`.
- Exports include a `synthetic_warning` column with the complete required warning.
- No inspected query silently joins synthetic NDMA into real rainfall, monthly-indicator, or IPC tables.
- No fictional official-looking NDMA PDF was generated.

## H. Pipeline and operational integrity

Existing evidence records a successful Windows execution of `& .\scripts\run_pipeline.ps1` with exit code 0. It ran schema/source contracts, synthetic rainfall, synthetic NDMA, NDMA bulletin audit, and admin-panel/quality audit, and explicitly skipped Phase 3. The run reported 1,944 synthetic rainfall rows, 216 synthetic NDMA rows, 180 archive references, 9 verified documents, 455 evidence records, and the preserved mismatch.

Focused regressions reported 11 passed and the full suite reported **131 passed**. Synthetic persistence tests cover natural-key idempotency. A new pipeline run was not performed during this read-only audit because it writes/replaces artifacts and quality checks may update quality flags; the existing successful run and read-only persisted inspection were used instead.

The Windows script has strict error handling and subprocess exit checks. `scripts/run_pipeline.sh` is divergent, invokes older/Phase-3-oriented entry points, and lacks credential redaction; it is not the verified workflow.

## I. Security and configuration

Positive evidence: `.env.example`, configuration-based credentials, IPC HTTPS/timeout/cache/key-redaction tests, Windows pipeline redaction, and no audited `eval`/`exec`, unsafe pickle/YAML loading, `verify=False`, or HTTP ingestion endpoint.

Risks found (not remediated because this audit is read-only):

1. **High:** `boundaries.py` accepts remote `gjDownloadURL` metadata and `utils.download_file()` follows redirects without an approved-host/final-host constraint; this is an SSRF/supply-chain boundary.
2. **High:** `scripts/run_pipeline.sh` logs subprocess output without the PowerShell credential redaction.
3. **Medium:** `requirements.txt` contains `pyyamlmatplotlib`, apparently combining two package names.
4. **Medium:** `dataset_source.open_status` contains mixed lower/upper-case conventions compared with `SourceStatus`.
5. **Low:** the fixed-path Streamlit reader is suitable for this prototype but not an untrusted-file ingestion boundary.

No secret values are reproduced.

## J. Original acceptance matrix

The literal Phase 2 categories **A–G** and tests **T-01–T-22** were not found in repository files, supplied DOCX text, tracked history, or test names. The available original vocabulary is Handoff `T1.0–T1.9`, `T2.1–T2.7`, `TB1–TB6`, Blueprint `TC-01–TC-16`, and repository `Phase 2A Steps 1–8`. Their meanings must not be invented or renamed.

| Available criterion | Evidence-backed status |
|---|---|
| T1.0 environment/config | Complete with dependency/clean-install limitation |
| T1.1 boundaries | Complete |
| T1.2 CHIRPS Route 1 | Complete with documented limitation; synthetic fallback complete |
| T1.3 zonal/Route 2 comparison | Partially complete; live CHC acceptance unavailable |
| T1.4 NDMA structured | Complete with documented limitation |
| T1.5 IPC | Complete |
| T1.6 ERA5 | Complete within approved stub scope |
| T1.7 vulnerability | Partially complete; no supplied extract |
| T1.8 admin panel | Complete with documented limitation |
| T1.9 quality | Complete with documented limitation; conflict remains flagged |
| T2.x/TBx downstream/model items | Out of scope for Phase 2-only audit; zero model/forecast/DRI rows is expected |
| TC-01–TC-16 | Partially verified through available tests/evidence; exact mapping not reconstructed |
| A–G and T-01–T-22 | Not verified because definitions are absent, not because implementation was declared failed |

## K. Defect and risk register

| ID | Severity | Location | Finding | Prototype impact | Recommended remediation |
|---|---|---|---|---|---|
| AUD-001 | High | `boundaries.py`, `utils.py` | Download host/redirects are not allowlisted | Does not block preserved demo; blocks production acquisition | Restrict HTTPS scheme, hosts, redirects, content type and size |
| AUD-002 | High | `scripts/run_pipeline.sh` | Persistent logs lack credential redaction | Does not block verified Windows path | Add redaction or retire divergent script |
| AUD-003 | Medium | `vulnerability.py`, warehouse | WorldPop/WPdx are PENDING with no supplied extract | Blocks vulnerability-complete claims only | Supply licensed/checksummed files and run existing integration |
| AUD-004 | Medium | `requirements.txt` | `pyyamlmatplotlib` dependency typo | Clean setup risk; existing environment already ran tests | Correct in separately authorised remediation and test isolated install |
| AUD-005 | Medium | acceptance documentation | A–G/T-01–T-22 meanings unavailable | Limits formal sign-off, not runtime demo | Supply authoritative matrix |
| AUD-006 | Medium | NDMA/CHIRPS evidence | Official historical coverage incomplete/blocked | Blocks official-source claims, not approved synthetic prototype | Do not reopen without explicit authorization |
| AUD-007 | Low | Streamlit pages | Several pages remain shells | Limits UI completeness, not current demo | Separate UI scope if required |

## L. Final readiness decision

1. **Phase 1 integrity:** PASS WITH WARNINGS for covered implementation and regression evidence.
2. **Phase 2 implementation completeness:** SUBSTANTIALLY COMPLETE WITH DOCUMENTED LIMITATIONS.
3. **Data pathway completion:** approved synthetic rainfall and NDMA pathways COMPLETE; real geoBoundaries/IPC and structured paths complete as above; WorldPop/WPdx PARTIALLY COMPLETE.
4. **Data integrity/provenance:** PASS WITH WARNINGS; counts, keys, checksums, separation, missingness, and known conflict were verified.
5. **Application readiness:** READY WITH WARNINGS for the limited prototype demonstration.
6. **Operational prototype readiness:** READY WITH WARNINGS, not production-ready.
7. **Scientific validation:** NOT PERFORMED and NOT CLAIMED.

## M. Recommended next actions

1. Obtain the authoritative A–G/T-01–T-22 acceptance matrix for formal traceability.
2. Supply approved WorldPop/WPdx extracts if vulnerability-dependent features are required.
3. Harden download host/redirect/content validation before unattended acquisition.
4. Resolve Bash log redaction and dependency declaration issues in a separately authorised remediation.
5. Preserve all synthetic warnings and official-source limitations; do not reopen accepted fallback decisions.
6. Do not start Phase 3, model training, forecasting, DRI computation, or scientific validation as part of this audit.

**Preservation statement:** Existing implementation, user changes, original documents, checksums, generated artifacts, database contents, logs, and evidence were preserved. All changes remain unstaged and uncommitted.