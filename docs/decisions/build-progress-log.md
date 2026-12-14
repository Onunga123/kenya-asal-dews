# Build progress log

## Status: ongoing

Tracks phase/step completion against Handoff Table 18's build sequence
(Phase 2A Step 4 = boundaries.py, Step 5 = chirps.py + zonal.py, etc.),
recording what is done, what is tested, and any blockers that are not code
defects.

## Phase 2A Step 4: src/ingestion/boundaries.py -- closed

- Implemented, unit + e2e tested (8/8 passing in isolation, 33/33 full
  suite with no regressions).
- Live acceptance run against the real geoBoundaries API: 47 ADM1, 290
  ADM2, all 290 matched to a parent county, all six corridor counties
  flagged, sanity plot saved -- exact match to Handoff's stated target.
- Committed a43ab2c, pushed.

## Phase 2A Step 5: src/ingestion/chirps.py + src/geospatial/zonal.py -- Route 1 closed, Route 2 live verification pending

### zonal.py

- Implemented, 5/5 unit tests passing.

### chirps.py Route 1 (run_fastpath, Baobabtech admin parquet, 2024 onward)

- Implemented per ADR-001 Section 3/4/5/6.
- Found and fixed a real validation-scope bug against the live data: the
  global parquet carries NaN rainfall_mm for countries outside CHIRPS'
  60N-60S coverage (confirmed live: Norway, Russia, Iceland, Finland,
  Sweden, and some small Pacific states). ADR-001 Section 4 already
  qualifies the rainfall check as "inside coverage"; the fix restricts
  row-level validation to the Kenya-ADM1 subset, matching ADR-001's own
  V11 verification scope. Schema validation still runs on the whole file.
- Live acceptance run against the real Baobabtech service, 13 Dec 2026:
  years_fetched=3 (2024-2026), rows_written=204 (6 counties x 34 months,
  matching the partial 2026 year through October), counties_found=6.
  Matches Handoff/ADR-001 expectations.
- 7/7 unit tests passing, including a regression test locking in the
  coverage-gap tolerance.

### chirps.py Route 2 (run_history, official CHC Africa GeoTIFFs, 1981-2023 + 2024 comparison-only) -- implementation complete, live verification pending

- Implemented per ADR-001 Section 4/5/6/7/8 and the addendum (overlap
  comparison, R7/R8).
- 4/4 unit tests passing against synthetic raster fixtures (production
  path, bad-CRS rejection, overlap-comparison report, and the addendum's
  own required check that the comparison-only pull never writes to
  monthly_indicator).
- **Live acceptance run (real download) could not be attempted**:
  data.chc.ucsb.edu is unreachable from this machine as of 13 Dec 2026 --
  DNS resolves (128.111.100.31), but both ICMP ping and a TCP connection
  to port 443 time out with no response, while every other tested host
  (GitHub, Baobabtech) connects normally. This is consistent with an
  earlier finding in this project's working sessions: the same host could
  not be reached via web-fetch (robots-disallowed) or the built-in browser
  (navigation denied) either. This looks like either a temporary outage at
  UC Santa Barbara or a routing/regional block between this network and
  that host, not a code defect or a wrong URL -- ADR-001's own V1/V2 live
  verification already confirmed this exact host and path are correct
  (550 files, 1981-01 to 2026-10, no gaps).
- **Decision (13 Dec 2026): hold the live Route 2 run.** Do not retry
  repeatedly, switch data sources, or weaken the ADR-001-specified
  source/coverage requirements. Revisit when connectivity to
  data.chc.ucsb.edu is confirmed restored.
- Both files and all tests are complete and fully verified except for
  this one live network step. Not yet committed -- commit is held pending
  a decision on whether to commit Route 1 + fully-tested-but-not-live-run
  Route 2 together, or wait for Route 2's live run first.

## Open items carried from earlier records

- Turkana_DEWS_PRD_v2.docx has never been supplied (see
  document-inventory.md, status: open).
## Phase 2A Step 6: src/ingestion/ipc_api.py + src/geospatial/mapping.py -- closed

- Implemented per Handoff Table 10 (pipeline steps) and Table 3 (OpenAPI
  spec), governed by a live reconnaissance pass against api.ipcinfo.org
  that found the real /areas/{id}/{period} schema differs substantially
  from the Handoff's documented prose (area id is aar_id not id; no
  from/to validity dates at all; period is ipc_period; no risk_of_famine
  field; population is flat phase1_population..phase5_population, not a
  phases[] array; phase3_worse_population/percentage are derived from
  population_min/population_percentage_min, not the always-null
  population_phase_worse pair -- verified by exact live arithmetic, not
  assumed). All findings are disclosed in ipc_api.py's module docstring.
- mapping.py (IPC area <-> corridor county matching, title-first then
  centroid-in-polygon fallback): 6/6 unit tests passing.
- ipc_api.py: 15/15 unit tests passing, including validate_response,
  clean_and_transform, and run()'s cache-first/fallback/conflict-detection
  orchestration against mocked network calls.

### Incident (13 Dec 2026): accidental live call during testing

- A test (test_run_raises_when_no_key_and_no_cache) passed key=None
  intending to simulate "no key configured", but run()'s own fallback
  (key = key if key is not None else _ENV_IPC_API_KEY) substituted the
  real .env key, triggering an unintended live pull against api.ipcinfo.org
  and writing real data into config/admin_mapping.csv (176 rows across 7
  analyses) before a separate, genuine schema finding (overall_phase: 0,
  below) caused that run to crash partway through.
- Decision: deleted the accidentally-generated config/admin_mapping.csv
  (never committed, so no git history was affected) rather than keep or
  reconstruct it, since the authoritative first build of that file should
  come from a deliberate, intentional acceptance run, not an accidental
  one made before the overall_phase fix existed.
- Fixed the test itself (not production code) to patch the module's
  env-sourced key constant directly, isolating it from whatever is
  actually in .env, plus an isolated mapping_path. Verified the fix holds
  even with a real key simulated in the environment. No change was needed
  to run()'s own key-fallback behaviour, which is correct as designed.

### Finding: overall_phase can legitimately be 0 ("not yet classified")

- Confirmed live on analysis 33434319 ("Kenya - Acute Food Insecurity
  January 2023 (SRA)"), area "Elgeyo-Marakwet" (aar_id 33434380):
  estimated_population is known but every phase population is 0,
  population_min is "0", justification is empty, and color is "#ddd" --
  grey, distinct from the real phase 1-5 colour ramp. This is IPC's own
  "not yet classified" marker, not a data error.
- validate_response() now accepts overall_phase 0..5 (was 1..5) and skips
  the phase-population-sum sanity check specifically when overall_phase
  is 0. clean_and_transform() maps a 0 to NULL (ipc_observation.
  overall_phase is CHECK BETWEEN 1 AND 5, unchanged) -- a mapping decision
  in this module, not a schema change. Regression tests added.

### Investigation: Turkana/Marsabit historical sub-area gaps

- Nine areas under one historical analysis (anl_id 69124006) appeared
  unmatched in the accidentally-generated mapping file: five Turkana
  sub-divisions (central, east-kibish-loima, north, south, west) and four
  Marsabit sub-divisions (laisamis, moyale, north horr, saku).
- Investigated with one approved, read-only live GET against that
  analysis: all nine have valid MultiPolygon geometry, and running
  mapping.py's exact centroid-containment logic directly against the live
  geometry resolves every one of them correctly (confirmed again in the
  Step 6 acceptance run below). The earlier unmatched state could not be
  reproduced or explained with available evidence; no code defect was
  found, and none of mapping.py or ipc_api.py needed changing.

### Live acceptance run (13 Dec 2026), authoritative config/admin_mapping.csv built

- Full pull: 19 analyses, 38 area-pulls (C+P), 212 ipc_observation rows
  written, 0 quarantined, all six corridor counties covered across both
  periods and 15-16 of the 19 analyses.
- All nine previously-unmatched sub-area records now resolve correctly
  via centroid (county_id populated, match_method=centroid), matching the
  investigation above.
- Conflicts correctly and explicitly reported every run, never silently
  resolved: Garissa county-level entry conflicting with its Dadaab
  sub-area; Turkana's six distinct area titles (county-level, Kakuma,
  Kalobeyei, and five historical sub-divisions) all resolving to the same
  county; Marsabit's four historical sub-divisions likewise. None of these
  were merged or force-excluded -- left in config/admin_mapping.csv for
  human review, as designed.
- Repeat-run correctness verified: ran three times (fresh pull, cached
  hit, forced refresh). ipc_observation row count identical (212) all
  three times, zero duplicate (analysis_id, area_id, period) groups,
  cache_used correctly false/true/false across the three runs. Provenance
  preserved: one dataset_source row per area-pull per run (114 total
  across the three test runs), none overwritten.
- Not yet committed -- combined push for Steps 5-8 is held pending
  completion of Steps 7-8 and the user's explicit approval, per the
  agreed Steps 5-8 working-milestone scope.
