# Kenya ASAL DEWS — Phase 1 / Phase 2 Post-Audit Remediation

**Date:** 14 December 2026
**Branch:** `master`
**Scope:** Four findings from `phase1_phase2_comprehensive_integrity_audit.md`. Phase 3 was not started.

## 1. Purpose and preservation constraints

This record documents the targeted remediation after the comprehensive integrity
audit. It does not replace the original audit. Existing Phase 1/Phase 2 changes,
source documents, raw files, Parquet artifacts, logs, synthetic pathways and
warehouse records were preserved. No Git history operation, dependency
installation, production-pipeline rerun, or `.env` change was performed.

Starting state was a dirty `master` working tree at
`a43ab2c2c526322afc910d98a64cad681d51cd38`, with the previously reported
Phase 1/Phase 2 modifications and untracked artifacts.

## 2. Recovery status

Before this resumption, download validation was substantially implemented,
the malformed dependency entry had been corrected, and WorldPop/WPdx files
were present but not persisted through the project warehouse. The remediation
report did not exist. The Bash redaction gap and dedicated download-security
regression coverage were unfinished.

## 3. Findings and corrections

### Issue 1 — Download redirect and host allowlisting

**Status: RESOLVED.**

The existing HTTPS-only, exact approved-host and global-IP validation was
preserved. Deterministic tests were added in `tests/test_ingestion_utils.py`
for malformed URLs, HTTP downgrade, unapproved hosts, embedded credentials,
private redirect destinations, redirect loops and request suppression. The
existing redirect validation and limit remain in `src/ingestion/utils.py`.

Focused utility tests: **23 passed** (including the new security cases).

### Issue 2 — Bash pipeline log redaction

**Status: RESOLVED.**

`redact_secrets` in `scripts/run_pipeline.sh` now covers authorization
assignments, API/access/refresh tokens, passwords and secrets, Bearer tokens,
credentials embedded in URLs, and sensitive URL query parameters. The filter
remains applied to subprocess output and `log()` messages, including errors and
summaries, without changing pipeline business logic.

The available Windows environment did not provide Bash, so the updated shell
patterns were statically validated for the requested credential classes. An
executed Bash capture test remains pending on a Bash-capable environment. The
production pipeline was not run because it can replace protected artifacts.

### Issue 3 — Malformed dependency entry

**Status: RESOLVED WITH ENVIRONMENT LIMITATION.**

`requirements.txt` contains standalone `pyyaml` and `matplotlib` entries and
does not contain `pyyamlmatplotlib`. No unrelated dependency was changed and no
package was installed. Runtime verification accurately remains blocked in the
existing environment: `import yaml` returned `ModuleNotFoundError`.

Manifest/static validation passed. Runtime import availability must be verified
only after a separately authorized environment installation.

### Issue 4 — WorldPop/WPdx persistence and provenance

**Status: RESOLVED.**

The existing `dataset_source` architecture was extended with nullable
`metadata_json` through schema migration 4. `src/ingestion/utils.py` now
supports structured metadata and stable source IDs. The existing
`vulnerability.integrate_real_sources` path now validates the supplied file
hashes, records verifiable raster and WPdx processing metadata, writes two
stable provenance rows, and upserts the six county vulnerability rows.

No source was reacquired. No table replacement or delete was used.

#### Raw-file identity

| File | Size | SHA-256 |
|---|---:|---|
| `data/raw/worldpop/ken_pop_2025_CN_100m_R2025A_v1.tif` | 69,758,881 bytes | `6162371d85ad34b0ae8032dc04cbeb86fcd1687b51abad363979b3150ee5d716` |
| `data/raw/wpdx/wpdx_enhanced_ken.csv` | 10,661,478 bytes | `79062d2463daff90cdb7f1adde5306c59d212f254aa1afc12df8f55e4c08c528` |

WorldPop metadata persisted includes reference year 2025, EPSG:4326, one
band, Float32, approximately 100m resolution, NoData `-99999`, bounds,
embedded tags and the CC-BY-4.0 license supported by the raster metadata.
WPdx metadata persisted includes 21,953 data rows, coordinate validation,
target-county row counts, unmatched-row count and the explicit functional
status/haversine-distance method. No WPdx license was invented.

#### Actual project warehouse evidence

The real `data/processed/warehouse.duckdb` was migrated from schema 3 to 4 and
the integration was run twice using the existing function and upsert mechanism.
Both runs wrote six logical vulnerability rows; the final table contained six
rows, not duplicates. Provenance rows were persisted with the expected hashes:

- `WorldPop_KEN_2025_R2025A_v1`: row count 6, `CC-BY-4.0`, expected WorldPop hash,
  non-null structured metadata.
- `WPdx_KEN_supplied_extract`: row count 21,953, expected WPdx hash, non-null
  structured metadata.

Persisted populations were Garissa 1,286,927; Isiolo 403,182; Mandera
1,026,335; Marsabit 599,392; Turkana 1,073,177; and Wajir 906,354.
Marsabit retained 0.0 km based on acceptable functional points. Garissa,
Isiolo, Mandera, Turkana and Wajir retained `NULL` distances because adequate
functional evidence was absent. Functionality was not inferred.

## 4. Verification

- `python -m pytest tests/test_ingestion_utils.py tests/test_source_contracts.py -q`: **23 passed**.
- `python -m pytest tests/test_source_contracts.py tests/test_db.py -q`: **17 passed**.
- `python -m pytest -q`: **141 passed**.
- `python -m py_compile src/db.py src/ingestion/utils.py src/ingestion/vulnerability.py`: passed.
- Bash execution: unavailable in this Windows environment; `scripts/run_pipeline.sh`
  was statically inspected, not executed.
- `import app`: passed; expected bare Streamlit context warnings were emitted.
- Synthetic rainfall and synthetic NDMA warehouse counts remained **1,944** and
  **216**, respectively, after the real vulnerability integration.
- Existing Phase 1 baseline counts remained intact: 47 counties, 290
  sub-counties, 204 monthly indicators, 25 structured rainfall observations,
  and 212 IPC observations.
- Existing Windows pipeline exit-code-0 evidence from the audit was preserved;
  the pipeline was not rerun because it can overwrite protected artifacts.
- No Git history operation was performed. All changes remain unstaged and
  uncommitted.

## 5. Exact files changed by this remediation

- `src/db.py` — schema migration 4 and `metadata_json` source column.
- `src/ingestion/utils.py` — expanded URL redaction and structured/stable
  provenance support.
- `src/ingestion/vulnerability.py` — fixity checks, metadata capture, stable
  WorldPop/WPdx provenance and existing-row upsert integration.
- `tests/test_ingestion_utils.py` — deterministic security and redaction tests.
- `scripts/run_pipeline.sh` — Bash log-redaction hardening.
- `requirements.txt` — standalone `pyyaml` and `matplotlib` entries (already
  present at recovery and preserved).
- `docs/decisions/phase1_phase2_post_audit_remediation.md` — this report.

Other dirty or untracked files were pre-existing Phase 1/Phase 2 work and were
left untouched.

## 6. Remaining limitations and readiness decision

The existing `.venv` does not contain PyYAML, so runtime import verification
for `yaml` remains an environment limitation; installing it was explicitly out
of scope. The production pipeline was not rerun, with prior exit-code-0
evidence retained. These limitations do not conceal an unresolved code,
security, or warehouse-persistence defect in the four remediation findings.

### REMEDIATION SUBSTANTIALLY COMPLETE — LIMITED BLOCKERS

The four findings are implemented and the full regression suite passes. The
remaining narrowly identified blockers are (1) PyYAML runtime import pending a
separately authorized environment change and (2) no new production-pipeline
exit code because rerunning it risks protected artifacts. Phase 1 and approved
Phase 2 synthetic pathways remain intact. Phase 3 has not started.
