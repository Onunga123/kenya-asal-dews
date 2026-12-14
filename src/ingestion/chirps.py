"""CHIRPS v3 monthly rainfall ingestion: Route 1 (Baobabtech admin parquet,
2024 onward) and Route 2 (official CHC Africa GeoTIFFs, 1981-2023, plus a
2024 comparison-only pull). Governed by ADR-001 and its addendum
(docs/decisions/), which settle every URL, split and tolerance used here;
nothing here is a fresh decision.

Base URLs (both independently verified live before this module was written,
not taken on trust from the ADR alone):
- Baobabtech/data-geo catalogue: https://data-geo.baobabtech.app/catalog.json
  confirms a "chirps" dataset with admin base
  https://data-geo.baobabtech.app/chirps/v3.0/admin/, parquet naming
  "{YYYY}.parquet" + "units.parquet", and a latest.json whose last_month
  (2026.10) matched ADR-001 own live finding exactly.
- Official CHC Africa monthly GeoTIFFs: data.chc.ucsb.edu, the Climate
  Hazards Center own distribution host (confirmed from CHC own site,
  which names data.chc.ucsb.edu as its data-download host). The exact file
  listing could not be re-fetched in this session (robots-disallowed to
  automated fetch, and the built-in browser could not reach it here either)
  -- this module relies on ADR-001 own live verification of that listing
  (550 files, chirps-v3.0.YYYY.MM.tif, 1981-01 to 2026-10, no gaps).

Unit matching (ADR-001 Section 3): the parquet shape_id is geoBoundaries
raw shapeID, not its ISO code -- but this project's county_id is the ISO
code (shapeISO) wherever geoBoundaries provides one, which it does for
every Kenya county (verified in Phase 2A Step 4: county_id is "KE-01".."KE-
47" throughout). So shapeID is not stored anywhere in the county table, and
matching is instead resolved at runtime from the ADM1 GeoJSON cached by
src/ingestion/boundaries.py in data/raw/geometry/ -- the same file carries
both shapeISO and shapeID for every feature. Primary match is by shapeID;
name matching is the documented fallback. Any of the six corridor counties
not found by either method fails loudly (never guessed).
"""

from __future__ import annotations

import csv
import json
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import rasterio
import requests

from config.logging_config import get_logger
from config.settings import PROJECT_ROOT
from src import db
from src.geospatial import zonal
from src.ingestion import boundaries, utils

logger = get_logger(__name__)

BAOBABTECH_BASE = "https://data-geo.baobabtech.app"
BAOBABTECH_ADMIN_BASE = f"{BAOBABTECH_BASE}/chirps/v3.0/admin"

# ADR-001 Section 1 (V1/V2), live-verified in that record: official CHC
# Africa monthly GeoTIFFs, chirps-v3.0.YYYY.MM.tif, 1981-01 to 2026-10.
CHC_AFRICA_MONTHLY_BASE = "https://data.chc.ucsb.edu/products/CHIRPS/v3.0/monthly/africa/tifs"

RAW_CHIRPS_DIR = PROJECT_ROOT / "data" / "raw" / "chirps"
MANIFEST_PATH = RAW_CHIRPS_DIR / "manifest.json"
OVERLAP_REPORT_PATH = PROJECT_ROOT / "data" / "processed" / "chirps_overlap_report.csv"

# ADR-001 Section 3: Route 1 is the sole production source for 2024 onward.
PRODUCTION_START_YEAR = 2024

# ADR-001 Section 7 (R7) / addendum: Route 2 is the sole production source
# for 1981-2023; it also pulls 2024's 12 official files for comparison only.
HISTORY_START_YEAR = 1981
HISTORY_END_YEAR = 2023
OVERLAP_YEAR = 2024
OVERLAP_TOLERANCE_PCT = 10.0  # ADR-001 R8 / addendum: within_tolerance threshold

CHIRPS_RESOLUTION_DEG = 0.05
_RES_TOL = 1e-6

EXPECTED_PARQUET_COLUMNS = {
    "iso3", "level", "shape_id", "shape_name", "month",
    "rainfall_mm", "normal_mm", "anomaly_mm", "percent_of_normal",
    "area_km2", "area_inside_km2",
}

_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def _corridor_shape_maps() -> tuple[dict[str, str], dict[str, str]]:
    """Build {shapeID: county_id} and {normalised shapeName: county_id} for
    the six corridor counties, from the ADM1 GeoJSON boundaries.py cached in
    Phase 2A Step 4. Raises if that cache is missing -- Step 4 must run first.
    """
    adm1_path = boundaries.RAW_GEOMETRY_DIR / "geoBoundaries-KEN-ADM1.geojson"
    if not adm1_path.exists():
        raise FileNotFoundError(
            f"{adm1_path} not found -- run src.ingestion.boundaries.run() first "
            "(Phase 2A Step 4) so the ADM1 geometry cache exists."
        )
    adm1 = gpd.read_file(adm1_path)

    by_shape_id: dict[str, str] = {}
    by_name: dict[str, str] = {}
    found_names: set[str] = set()
    for _, feature in adm1.iterrows():
        name = str(feature["shapeName"]).strip()
        if name not in boundaries.CORRIDOR_COUNTIES:
            continue
        county_id = boundaries._shape_id(feature)  # the ISO code, for our six counties
        by_shape_id[str(feature["shapeID"])] = county_id
        by_name[name.lower()] = county_id
        found_names.add(name)

    missing = boundaries.CORRIDOR_COUNTIES - found_names
    if missing:
        raise ValueError(
            f"Corridor counties missing from the cached ADM1 geometry: {sorted(missing)}"
        )
    return by_shape_id, by_name


def _resolve_county_id(
    shape_id: Any, shape_name: Any, by_shape_id: dict[str, str], by_name: dict[str, str]
) -> str | None:
    """Primary match by shapeID, name match as fallback. None means this
    parquet row is not one of our six corridor counties (expected: the
    parquet carries all 47 KEN ADM1 units, we only want six).
    """
    county_id = by_shape_id.get(str(shape_id))
    if county_id is not None:
        return county_id
    return by_name.get(str(shape_name).strip().lower())


def _append_manifest(entries: list[dict[str, Any]]) -> None:
    """Append entries to data/raw/chirps/manifest.json (ADR-001 Section 5):
    per-file fields that are not warehouse columns -- route, role, product
    version, domain, stage, file month, ETag, Last-Modified, byte size.
    """
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, Any]] = []
    if MANIFEST_PATH.exists():
        existing = json.loads(MANIFEST_PATH.read_text())
    existing.extend(entries)
    MANIFEST_PATH.write_text(json.dumps(existing, indent=2))


def _validate_fastpath_schema(df: pd.DataFrame, year: int) -> None:
    """ADR-001 Section 4, Route 1: exact schema match. Checked on the whole
    file (schema is a file-wide property, independent of which countries'
    rows are in or out of CHIRPS' latitude coverage).
    """
    actual_columns = set(df.columns)
    if actual_columns != EXPECTED_PARQUET_COLUMNS:
        raise ValueError(
            f"{year}.parquet schema mismatch: expected {sorted(EXPECTED_PARQUET_COLUMNS)}, "
            f"got {sorted(actual_columns)}"
        )


def _validate_fastpath_frame(df: pd.DataFrame, year: int) -> None:
    """ADR-001 Section 4, Route 1, row-level checks: month parses inside
    the file's year; no duplicate (shape_id, month); rainfall_mm >= 0 and
    never NaN/-9999 "inside coverage"; area_inside_km2 > 0.

    Caller passes the Kenya-ADM1 subset only, not the whole global parquet.
    ADR-001 V3 records CHIRPS' coverage as 60N-60S; countries partly or
    wholly outside that band (confirmed live: Norway, Russia, Iceland,
    Finland, Sweden, and a few small Pacific states) carry NaN rainfall_mm
    in the Baobabtech parquet for cells with no underlying CHIRPS pixel.
    ADR-001 Section 4 itself qualifies the rainfall check as "inside
    coverage", and its own V11 live verification validated only the six
    corridor counties\' 72 rows, not the full global file. All six
    corridor counties, and all of Kenya, lie well inside the coverage band,
    so this is a scope fix, not a loosening of the check for data we use.
    """
    for month_str in df["month"]:
        m = _MONTH_RE.match(str(month_str))
        if not m or int(m.group(1)) != year:
            raise ValueError(f"{year}.parquet: row month {month_str!r} does not parse inside {year}")

    dup = df.duplicated(subset=["shape_id", "month"])
    if dup.any():
        raise ValueError(f"{year}.parquet: duplicate (shape_id, month) rows: {df.loc[dup, ['shape_id','month']].to_dict('records')}")

    bad_rainfall = df["rainfall_mm"].isna() | (df["rainfall_mm"] < 0) | (df["rainfall_mm"] == -9999)
    if bad_rainfall.any():
        raise ValueError(f"{year}.parquet: {int(bad_rainfall.sum())} row(s) with invalid rainfall_mm")

    bad_area = df["area_inside_km2"].isna() | (df["area_inside_km2"] <= 0)
    if bad_area.any():
        raise ValueError(f"{year}.parquet: {int(bad_area.sum())} row(s) with non-positive area_inside_km2")


def _fetch_parquet_year(year: int, session=None, conn=None) -> Path | None:
    """Download {year}.parquet (ETag-checked, immutable once cached under
    its build date -- ADR-001 Section 6). Returns None (not an error) when
    the server has no file yet for a future year; raises for any other
    failure, including a missing 2024 baseline file.
    """
    session = session or utils.get_session()
    url = f"{BAOBABTECH_ADMIN_BASE}/{year}.parquet"

    head = session.head(url, timeout=utils.DEFAULT_TIMEOUT, allow_redirects=True)
    if head.status_code == 404:
        if year == PRODUCTION_START_YEAR:
            raise ValueError(f"Expected production baseline file missing: {url} returned 404")
        logger.info("%s not yet published (404) -- stopping year discovery here.", url)
        return None
    head.raise_for_status()

    etag = head.headers.get("ETag", "")
    last_modified = head.headers.get("Last-Modified", "")
    build_date = (
        datetime.strptime(last_modified, "%a, %d %b %Y %H:%M:%S %Z").strftime("%Y-%m-%d")
        if last_modified
        else datetime.now(timezone.utc).strftime("%Y-%m-%d")
    )

    dest_dir = RAW_CHIRPS_DIR / "parquet" / build_date
    dest = dest_dir / f"{year}.parquet"

    manifest_etags = {
        e["url"]: e.get("etag")
        for e in (json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.exists() else [])
    }
    if dest.exists() and manifest_etags.get(url) == etag and etag:
        logger.info("%s unchanged (ETag match) -- skipping download.", url)
        return dest

    result = utils.download_file(url, dest, session=session)

    gdf_rows = pd.read_parquet(dest)
    utils.log_provenance(
        dataset_name=f"chirps_v3_admin_{year}",
        organisation="data-geo (Baobabtech), third-party re-publication of CHC CHIRPS v3; not endorsed by CHC",
        access_url=url,
        license="CC BY 4.0",
        sha256=result["sha256"],
        row_count=len(gdf_rows),
        open_status="open",
        conn=conn,
    )
    _append_manifest([{
        "url": url, "route": "baobabtech_parquet", "role": "production",
        "product_version": "v3.0", "domain": "admin", "stage": "final",
        "file_year": year, "etag": etag, "last_modified": last_modified,
        "bytes": result["bytes"], "sha256": result["sha256"],
    }])
    return dest


def run_fastpath(conn=None, end_year: int | None = None) -> dict[str, int]:
    """Route 1: fetch the Baobabtech admin parquet for every production
    year from 2024 up to end_year (default: the current calendar year),
    stopping early if a later year is not yet published. Filters to the six
    corridor counties at ADM1, validates, and upserts monthly_indicator.
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)
    session = utils.get_session()

    by_shape_id, by_name = _corridor_shape_maps()
    end_year = end_year or datetime.now(timezone.utc).year

    found_counties: set[str] = set()
    all_rows: list[dict[str, Any]] = []

    for year in range(PRODUCTION_START_YEAR, end_year + 1):
        path = _fetch_parquet_year(year, session=session, conn=conn)
        if path is None:
            break

        df = pd.read_parquet(path)
        _validate_fastpath_schema(df, year)

        kenya_adm1 = df[(df["iso3"] == "KEN") & (df["level"] == "ADM1")]
        _validate_fastpath_frame(kenya_adm1, year)
        for _, row in kenya_adm1.iterrows():
            county_id = _resolve_county_id(row["shape_id"], row["shape_name"], by_shape_id, by_name)
            if county_id is None:
                continue  # one of the other 41 KEN counties -- not one of ours
            found_counties.add(county_id)
            year_str, month_str = row["month"].split("-")
            all_rows.append({
                "indicator_id": str(uuid.uuid4()),
                "admin_id": county_id,
                "admin_level": "adm1",
                "year": int(year_str),
                "month": int(month_str),
                "chirps_mm": float(row["rainfall_mm"]),
                "data_through": True,
            })

    missing = set(by_name.values()) - found_counties
    if missing:
        raise ValueError(f"Corridor counties never found in the parquet: {sorted(missing)}")

    written = db.upsert_rows("monthly_indicator", all_rows, conn=conn) if all_rows else 0
    return {
        "years_fetched": len({r["year"] for r in all_rows}),
        "rows_written": written,
        "counties_found": len(found_counties),
    }


def _corridor_geometries() -> list[tuple[str, Any]]:
    """[(county_id, geometry)] for the six corridor counties, from the same
    cached ADM1 GeoJSON _corridor_shape_maps() uses.
    """
    adm1_path = boundaries.RAW_GEOMETRY_DIR / "geoBoundaries-KEN-ADM1.geojson"
    if not adm1_path.exists():
        raise FileNotFoundError(
            f"{adm1_path} not found -- run src.ingestion.boundaries.run() first."
        )
    adm1 = gpd.read_file(adm1_path)
    result = []
    for _, feature in adm1.iterrows():
        name = str(feature["shapeName"]).strip()
        if name in boundaries.CORRIDOR_COUNTIES:
            result.append((boundaries._shape_id(feature), feature.geometry))
    if len(result) != len(boundaries.CORRIDOR_COUNTIES):
        found = {cid for cid, _ in result}
        raise ValueError(f"Expected {len(boundaries.CORRIDOR_COUNTIES)} corridor geometries, found {len(found)}")
    return result


def _download_with_backoff(url: str, dest: Path, session, max_attempts: int = 3) -> dict[str, Any]:
    """utils.download_file(), retried with utils.backoff() on a retryable
    HTTP status (429/5xx) -- ADR-001 Section 6: "Route 2 runs with 8 workers
    and backoff from ingestion/utils.py." download_file() itself has no
    retry loop (only fetch() does), so it is applied here at the call site.
    """
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return utils.download_file(url, dest, session=session)
        except requests.exceptions.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status in utils.RETRYABLE_STATUS and attempt < max_attempts:
                logger.warning("Retryable status %s downloading %s (attempt %s/%s)", status, url, attempt, max_attempts)
                time.sleep(utils.backoff(attempt))
                last_exc = exc
                continue
            raise
    raise last_exc  # pragma: no cover


def _month_range(start_year: int, end_year: int):
    for year in range(start_year, end_year + 1):
        for month in range(1, 13):
            yield year, month


def _validate_raster(path: Path) -> None:
    """ADR-001 Section 4, Route 2: CRS EPSG:4326 and 0.05 deg resolution
    checked on every file. Raises loudly on mismatch.
    """
    with rasterio.open(path) as src:
        if src.crs is None or src.crs.to_epsg() != 4326:
            raise ValueError(f"{path}: expected CRS EPSG:4326, got {src.crs}")
        res_x, res_y = src.res
        if abs(res_x - CHIRPS_RESOLUTION_DEG) > _RES_TOL or abs(res_y - CHIRPS_RESOLUTION_DEG) > _RES_TOL:
            raise ValueError(f"{path}: expected {CHIRPS_RESOLUTION_DEG} deg resolution, got ({res_x}, {res_y})")


def _fetch_month_files(
    year_months: list[tuple[int, int]], dest_dir: Path, session, workers: int = 8
) -> dict[tuple[int, int], Path]:
    """Download each year-month's official GeoTIFF concurrently (resumable
    via utils.download_file's size-match skip, backoff on transient errors).
    Returns {(year, month): path}, raising on the first non-retryable failure
    once all in-flight downloads have settled.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    results: dict[tuple[int, int], Path] = {}

    def _one(year: int, month: int) -> tuple[tuple[int, int], Path]:
        filename = f"chirps-v3.0.{year}.{month:02d}.tif"
        url = f"{CHC_AFRICA_MONTHLY_BASE}/{filename}"
        dest = dest_dir / filename
        download_result = _download_with_backoff(url, dest, session)
        return (year, month), (dest, download_result, url)

    errors: list[BaseException] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_one, year, month): (year, month) for year, month in year_months}
        for future in as_completed(futures):
            try:
                key, (dest, _download_result, _url) = future.result()
                results[key] = dest
            except BaseException as exc:  # noqa: BLE001 -- collected and raised after all settle
                errors.append(exc)

    if errors:
        raise errors[0]
    return results


def _zonal_means_for_file(path: Path, geometries: list[tuple[str, Any]]) -> dict[str, dict[str, Any]]:
    """Validate the raster, then compute the zonal mean/count for each of
    the six corridor counties against it. Raises if any county has zero
    valid pixels or a negative mean (ADR-001 Section 4).
    """
    _validate_raster(path)
    ids = [cid for cid, _ in geometries]
    geoms = [geom for _, geom in geometries]
    stats = zonal.polygon_mean(path, geoms, ids)
    for county_id, stat in stats.items():
        if stat["count"] <= 0:
            raise ValueError(f"{path}: zero valid pixels for county {county_id}")
        if stat["mean"] < 0:
            raise ValueError(f"{path}: negative mean ({stat['mean']}) for county {county_id}")
    return stats


def _log_history_provenance(
    path: Path, url: str, year: int, month: int, role: str, conn=None
) -> None:
    sha256 = utils.sha256_file(path)
    utils.log_provenance(
        dataset_name=f"chirps_v3_africa_{year}_{month:02d}",
        organisation="Climate Hazards Center, UC Santa Barbara",
        access_url=url,
        license="CC BY 4.0",
        sha256=sha256,
        row_count=1,
        open_status="open",
        conn=conn,
    )
    _append_manifest([{
        "url": url, "route": "chc_official", "role": role,
        "product_version": "v3.0", "domain": "africa_monthly", "stage": "final",
        "file_year": year, "file_month": month, "sha256": sha256,
    }])


def _write_overlap_report(rows: list[dict[str, Any]], path: Path = OVERLAP_REPORT_PATH) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "county", "month", "rainfall_mm_parquet", "rainfall_mm_official",
        "abs_diff_mm", "relative_diff_pct", "within_tolerance", "note",
    ]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def run_history(
    conn=None,
    start_year: int = HISTORY_START_YEAR,
    end_year: int = HISTORY_END_YEAR,
    workers: int = 8,
    overlap_year: int | None = OVERLAP_YEAR,
) -> dict[str, Any]:
    """Route 2: download official CHC Africa GeoTIFFs for start_year..
    end_year (production, 1981-2023 by default), zonal-mean them per
    corridor county, upsert monthly_indicator. If overlap_year is given
    (default 2024), also pulls its 12 official files as a comparison-only
    check against Route 1's parquet values for that year (ADR-001
    addendum) -- written only to the comparison report, never to
    monthly_indicator.
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)
    session = utils.get_session()
    geometries = _corridor_geometries()

    # --- Production: start_year..end_year -> monthly_indicator ---
    production_months = list(_month_range(start_year, end_year))
    paths = _fetch_month_files(production_months, RAW_CHIRPS_DIR / "africa_monthly", session, workers)

    rows: list[dict[str, Any]] = []
    for (year, month), path in paths.items():
        stats = _zonal_means_for_file(path, geometries)
        url = f"{CHC_AFRICA_MONTHLY_BASE}/chirps-v3.0.{year}.{month:02d}.tif"
        _log_history_provenance(path, url, year, month, role="production", conn=conn)
        for county_id, stat in stats.items():
            rows.append({
                "indicator_id": str(uuid.uuid4()),
                "admin_id": county_id,
                "admin_level": "adm1",
                "year": year,
                "month": month,
                "chirps_mm": float(stat["mean"]),
                "data_through": True,
            })

    written = db.upsert_rows("monthly_indicator", rows, conn=conn) if rows else 0

    result = {
        "months_fetched": len(paths),
        "rows_written": written,
        "counties": len(geometries),
    }

    if overlap_year is None:
        return result

    # --- Comparison-only: overlap_year's 12 official files, never written
    #     to monthly_indicator (ADR-001 addendum). ---
    overlap_months = list(_month_range(overlap_year, overlap_year))
    overlap_paths = _fetch_month_files(
        overlap_months, RAW_CHIRPS_DIR / "overlap_validation", session, workers
    )

    county_names = dict(
        conn.execute("SELECT county_id, adm1_name FROM county WHERE is_corridor").fetchall()
    )

    parquet_rows = conn.execute(
        "SELECT admin_id, month, chirps_mm FROM monthly_indicator "
        "WHERE admin_level = 'adm1' AND year = ?", [overlap_year]
    ).fetchall()
    parquet_by_key = {(admin_id, month): value for admin_id, month, value in parquet_rows}

    report_rows: list[dict[str, Any]] = []
    for (year, month), path in overlap_paths.items():
        stats = _zonal_means_for_file(path, geometries)
        url = f"{CHC_AFRICA_MONTHLY_BASE}/chirps-v3.0.{year}.{month:02d}.tif"
        _log_history_provenance(path, url, year, month, role="validation_only", conn=conn)

        for county_id, stat in stats.items():
            official = float(stat["mean"])
            parquet_value = parquet_by_key.get((county_id, month))
            if parquet_value is None:
                note = "no Route 1 (parquet) value found for this county-month; comparison skipped"
                report_rows.append({
                    "county": county_names.get(county_id, county_id), "month": f"{year}-{month:02d}",
                    "rainfall_mm_parquet": "", "rainfall_mm_official": round(official, 3),
                    "abs_diff_mm": "", "relative_diff_pct": "", "within_tolerance": "",
                    "note": note,
                })
                continue

            abs_diff = abs(parquet_value - official)
            if official == 0:
                relative_diff_pct = 0.0 if parquet_value == 0 else float("inf")
                note = "" if parquet_value == 0 else "official value is zero; relative % undefined, see abs_diff_mm"
            else:
                relative_diff_pct = (abs_diff / official) * 100.0
                note = ""
            within_tolerance = relative_diff_pct <= OVERLAP_TOLERANCE_PCT
            if not within_tolerance and not note:
                note = f"relative difference {relative_diff_pct:.1f}% exceeds {OVERLAP_TOLERANCE_PCT}% tolerance"

            report_rows.append({
                "county": county_names.get(county_id, county_id), "month": f"{year}-{month:02d}",
                "rainfall_mm_parquet": round(parquet_value, 3), "rainfall_mm_official": round(official, 3),
                "abs_diff_mm": round(abs_diff, 3), "relative_diff_pct": round(relative_diff_pct, 2),
                "within_tolerance": within_tolerance, "note": note,
            })

    report_path = _write_overlap_report(report_rows)
    result["overlap_report_path"] = str(report_path)
    result["overlap_rows"] = len(report_rows)
    result["overlap_within_tolerance"] = sum(1 for r in report_rows if r["within_tolerance"] is True)
    return result