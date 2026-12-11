# ADR-001: CHIRPS v3 data-source decision record (Phase 2A, Step 1)

| Field | Value |
|---|---|
| Status | **Proposed.** Awaiting rulings R7 and R8 below, and the PRD_v2 cross-check |
| Phase / step | Phase 2A, Step 1 (before any downloader code) |
| Date | 11 December 2026 |
| Governs | `src/ingestion/chirps.py`, `src/geospatial/zonal.py` (FR-03 / Handoff T1.2-T1.3) |
| Authority | Developer Handoff para 3, para 5, para 10, para 13 (T1.2, T1.3); Blueprint para 4-6 data audit. **PRD_v2 was not in the handoff package.** Every point that depends on PRD_v2 is marked *[PRD_v2 check]* |

## 1. What was verified live on 11 December 2026

The checks ran through the web-fetch tool and the built-in browser. The workspace shell is blocked from these hosts.

| # | Source | Result | Agrees with the documents? |
|---|---|---|---|
| V1 | CHC monthly root `data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/` | Subfolders `africa/`, `global/`, `latam/` | Yes |
| V2 | CHC Africa monthly `.../monthly/africa/tifs/` | **550 files**, `chirps-v3.0.YYYY.MM.tif`, **1981-01 to 2026-10** with no gaps (12 files in each of 1981, 2023, 2024 and 2025; 10 in 2026). About 4.7-5.6 MiB per file. 2026-10 was posted on 13 Nov 2026 | Yes, and the coverage is longer than the documents assumed |
| V3 | CHC README-CHIRPSv3.0.txt | v3.0 released 1 Jan 2025. 0.05 deg, 60N-60S. Africa monthly = **BIL, TIFF and PNG only** (NetCDF and COG exist only for the global domain). Final product is complete around the third week of the next month | Yes. It confirms that NetCDF is not needed |
| V4 | CHC CHIRPS v3 page | CC BY 4.0. Repository DOI 10.15780/G2JQ0P. Paper: Funk et al. (2026), Sci Data 13, 718, doi:10.1038/s41597-026-07096-4 | Yes, and it adds the paper citation |
| V5 | Baobabtech `chirps/v3.0/admin/{2024,2025,2026}.parquet` | HTTP 200, `application/vnd.apache.parquet`, accepts byte ranges. Sizes: 25,138,099 / 25,024,529 / 21,319,482 bytes. All files last modified **14 Nov 2026** | Yes |
| V6 | Baobabtech catalogue (`/catalog.json`, `/chirps`, `/chirps/latest.json`) | Admin parquet exists for **every year from 1981** (47 files = 46 years + `units.parquet`). `last_month` = **2026.10**. Built from the CHC **global monthly COGs**, not the Africa TIFFs. Method: area-weighted mean, 100 m sub-cells counted when their centre falls inside the polygon, each taking its enclosing 5 km CHIRPS value (no resampling). Boundaries are geoBoundaries gbOpen ADM0-ADM2. Includes a 1991-2020 normal computed by the publisher. The host says it is "not the Climate Hazards Center's service and not endorsed by it" | **No. See C2 and C5** |
| V7 | Parquet schema (read from file footers) | Year files: `iso3, level, shape_id, shape_name, month (YYYY-MM string), rainfall_mm, normal_mm, anomaly_mm, percent_of_normal, area_km2, area_inside_km2`. `units.parquet`: `iso3, level, shape_id, shape_name, area_inside_km2, cells_100m, chirps_cells, boundary_source, boundary_year, boundary_license` | New information |
| V8 | Nodata | The global COGs (the parquet's source) do **not** declare -9999 as nodata. The Africa TIFF nodata tag is **not yet checked** | New information |
| V9 | geoBoundaries KEN ADM1 API | 47 units, year 2020, **licence "Public Domain"**, source **RCMRD GeoPortal / Africa GeoPortal**, build date 2 Nov 2026 | **No. See C4** |
| V10 | geoBoundaries KEN ADM2 API | 290 units, year 2020, CC BY 3.0 IGO, source IEBC / OCHA ROSEA, build date 2 Nov 2026 | Yes |
| V11 | **Six counties present in the parquet as KEN ADM1** | **Not yet verified.** The in-browser check was refused. This is the first PowerShell command (para 8) | Pending |

## 2. Conflicts and gaps that need a ruling

- **C1. PRD_v2 is missing.** Only the Handoff and the Blueprint were supplied. The 10% overlap tolerance and the FR-03 wording come from the Blueprint, whose PRD sections PRD_v2 supersedes. *[PRD_v2 check]*
- **C2. Route 1 is wider than the documents describe.** The documents treat the parquet as a 2024-2026 source. Live, it covers 1981-2026-10.
- **C3. As specified, the two routes do not overlap.** Route 2 is defined as 1981-2023 and Route 1 as 2024-2026, so no month exists in both. Yet FR-03 and T1.3 require an overlap comparison (Blueprint: at least 3 months).
- **C4. The ADM1 licence and source differ from the documents.** The documents give CC BY 3.0 IGO for both levels. Live, ADM1 is Public Domain from RCMRD and ADM2 is CC BY 3.0 IGO from IEBC/OCHA. Because the two levels come from different sources, ADM2 may not nest cleanly inside ADM1. This belongs to Phase 2D, but attribution and provenance must record each level separately.
- **C5. The aggregation methods differ.** Route 1 uses 100 m area weighting on the global COG. Handoff `zonal.py` uses the 5 km pixel-centre rule with `all_touched=False` on the Africa TIFFs. For large counties the means should differ only slightly. The difference is expected and gets reported. It is not a defect.

## 3. Decisions (the parts that need no new ruling)

| Item | Decision |
|---|---|
| Product | CHIRPS v3.0, **final** monthly. Preliminary, pentad, dekadal and daily products are not ingested in Phase 2A |
| Resolution / units | 0.05 deg, EPSG:4326, monthly total in mm |
| Route 1 (fast path) | Baobabtech admin parquet, `iso3='KEN'`, `level='ADM1'`, six counties. Columns used: `shape_id, shape_name, month, rainfall_mm, area_inside_km2`. `normal_mm`, `anomaly_mm` and `percent_of_normal` are stored raw but **never used** downstream. Our baseline is 2001-2020 (settings), and their normal is a third-party 1991-2020 product |
| Route 2 (official history) | CHC `monthly/africa/tifs/chirps-v3.0.YYYY.MM.tif` -> `zonal.polygon_mean()` per geoBoundaries ADM1 polygon. Pixel-centre rule, `all_touched=False`, **nodata -9999 always set explicitly** whatever the file tags say. Valid-pixel count recorded per county-month |
| Formats -> libraries | GeoTIFF -> **rasterio** (open, window, mask) and **rasterstats** (polygon zonal means), as Handoff Table 7 specifies. Parquet -> **pyarrow** (+ pandas). NetCDF -> **not needed**: Africa monthly has no NetCDF, so the netcdf4/rioxarray proposal stays withdrawn. Writes to the warehouse need the R1 storage ruling |
| Unit matching | Parquet `shape_id` is matched to our geoBoundaries ADM1 `shapeID`. Name matching is a fallback only. Any unmatched unit fails loudly, never guessed |
| Data-through | Final month **2026-10** on both routes (V2, V6). Record both `last_month` and the parquet build date (14 Nov 2026). 2026-11 final is expected around the third week of December 2026 |
| Volume | Route 1: 3 files approx 71.5 MB. Route 2: 516 files x approx 5 MB approx 2.6 GB (plus approx 0.17 GB if R7 is approved) |

## 4. Validation at load (fail loudly unless the item says "flag")

Route 1: exact schema match. `month` parses to a date inside the file's year. Six counties present at ADM1 with 12 months each (2026: up to `last_month`). No duplicate `(shape_id, month)`. `rainfall_mm` >= 0, never -9999 or NaN inside coverage. `area_inside_km2` > 0.

Route 2: CRS EPSG:4326 and 0.05 deg resolution checked on every file. File count equals the expected months. Valid pixels > 0 for every county-month. Every mean >= 0.

Both routes: months 1-12. Every row resolves to a `dataset_source` row. No month is imputed: a missing month stays missing, carries a flag and is reported.

## 5. Provenance

One `dataset_source` row per file with the Handoff para 10 columns: `dataset_name, organisation, access_url (host+path), license, accessed_at, sha256, row_count, open_status`.

Route 1 organisation: "data-geo (Baobabtech), third-party re-publication of CHC CHIRPS v3; not endorsed by CHC". Licence: CC BY 4.0.

Route 2 organisation: "Climate Hazards Center, UC Santa Barbara". Licence: CC BY 4.0. DOI 10.15780/G2JQ0P.

Extra per-file fields go into a raw manifest (`data/raw/chirps/manifest.json`), **not** new table columns, so the approved schema is unchanged: route, product version, domain, stage (final), file month, HTTP ETag, Last-Modified, byte size.

The in-product attribution string credits CHC with both citations from V4.

## 6. Caching

- Raw files are immutable. Route 1 goes to `data/raw/chirps/parquet/{build_date}/{YYYY}.parquet`, because the 2026 file is rebuilt monthly and must never be overwritten. Route 2 goes to `data/raw/chirps/africa_monthly/chirps-v3.0.YYYY.MM.tif`.
- Resume: a file is skipped when it exists and its size equals the server's Content-Length. Downloads go to `.part` and are renamed only when complete. Its sha256 is written to the manifest.
- Route 2 runs with 8 workers and backoff from `ingestion/utils.py`.
- Route 1 re-checks ETag on each run and downloads only when the ETag has changed.

## 7. Rulings requested (new, beyond section J R1-R6)

- **R7 Route scope and overlap (C2, C3).** Recommendation: keep the approved split. Route 2 rows serve 1981-2023 and Route 1 rows serve 2024 onwards. Route 2 also computes 2024-01 to 2026-10 (34 extra official files) for validation only, which gives a 34-month x 6-county overlap report. This keeps the independent check (assumption A1) intact without changing which route serves which years. **Approved in principle by the user; see the addendum for the implementation.**
- **R8 Overlap tolerance (C1).** The Blueprint sets <=10% relative difference on at least 3 months, otherwise documented. Recommendation: adopt it as written if PRD_v2 matches. Also report absolute differences, because relative difference is unstable in near-zero dry months (for example, 0.4 mm against 0.6 mm is a 50% difference). Treating such months as documented, rather than failed, would be a new rule, so it needs approval. **Settled by the user: apply the original requirement unchanged; report absolute differences as a supplementary diagnostic only.**

## 8. Outstanding live check (V11)

Not yet run/reported by the user. To be revisited before Phase 2A Step 3 (`src/ingestion/chirps.py`) begins.

```powershell
python -c "import pandas as pd; b='https://data-geo.baobabtech.app/chirps/v3.0/admin/'; six=['Turkana','Marsabit','Wajir','Mandera','Garissa','Isiolo']; u=pd.read_parquet(b+'units.parquet'); k=u[(u.iso3=='KEN')&(u.level=='ADM1')]; print('KEN ADM1 units:', len(k)); print(k[k.shape_name.isin(six)][['shape_id','shape_name','area_inside_km2','chirps_cells','boundary_source','boundary_year','boundary_license']].to_string()); r=pd.read_parquet(b+'2024.parquet'); s=r[(r.iso3=='KEN')&(r.level=='ADM1')&(r.shape_name.isin(six))]; print(s.groupby('shape_name')['month'].agg(['count','min','max'])); print(s['rainfall_mm'].describe().round(2).to_string())"
```

Expected: 47 KEN ADM1 units. All six counties listed with RCMRD / 2020 / Public Domain, which shows the parquet uses the same ADM1 vintage as V9. Each county shows 12 months, 2024-01 to 2024-12. Rainfall is non-negative. Any other result gets recorded here before Step 3.