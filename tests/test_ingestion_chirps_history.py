from __future__ import annotations

import csv
import uuid
from unittest.mock import MagicMock, patch

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import Polygon

from src import db as db_module
from src.ingestion import boundaries, chirps

CORRIDOR = ["Turkana", "Marsabit", "Wajir", "Mandera", "Garissa", "Isiolo"]
CORRIDOR_ISO = {name: f"KE-0{i+1}" for i, name in enumerate(CORRIDOR)}


def _square(minx, miny, maxx, maxy):
    return Polygon([(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)])


@pytest.fixture
def adm1_cache(tmp_path, monkeypatch):
    geom_dir = tmp_path / "geometry"
    geom_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(boundaries, "RAW_GEOMETRY_DIR", geom_dir)

    rows = []
    for i, name in enumerate(CORRIDOR):
        rows.append({
            "shapeName": name, "shapeISO": CORRIDOR_ISO[name],
            "shapeID": f"RAWID{i+1}", "shapeGroup": "KEN", "shapeType": "ADM1",
            "geometry": _square(i, 0, i + 1, 1),
        })
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
    path = geom_dir / "geoBoundaries-KEN-ADM1.geojson"
    gdf.to_file(path, driver="GeoJSON")
    return path


def _write_raster(path, county_values, crs="EPSG:4326"):
    """120x20 pixel grid at 0.05deg resolution, x:[0,6] y:[0,1]; 20 columns
    (1 county-width) per corridor county, each column block a flat value.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.zeros((20, 120), dtype="float32")
    for i, name in enumerate(CORRIDOR):
        data[:, i * 20:(i + 1) * 20] = county_values[name]
    transform = from_origin(0, 1, 0.05, 0.05)
    with rasterio.open(
        path, "w", driver="GTiff", height=20, width=120, count=1,
        dtype="float32", crs=crs, transform=transform, nodata=-9999.0,
    ) as dst:
        dst.write(data, 1)


@pytest.fixture
def production_month_values():
    return {"Turkana": 10.0, "Marsabit": 11.0, "Wajir": 12.0, "Mandera": 13.0, "Garissa": 14.0, "Isiolo": 15.0}


@pytest.fixture
def overlap_month_values():
    return {"Turkana": 20.0, "Marsabit": 50.0, "Wajir": 0.0, "Mandera": 15.0, "Garissa": 8.0, "Isiolo": 12.0}


def _seed_county_table(conn):
    rows = [
        {"county_id": CORRIDOR_ISO[name], "adm1_name": name, "adm1_pcode": CORRIDOR_ISO[name],
         "centroid_lat": 0.0, "centroid_lon": 0.0, "is_corridor": True}
        for name in CORRIDOR
    ]
    db_module.upsert_rows("county", rows, conn=conn)


def _mock_download(fixture_values_by_year: dict):
    """fixture_values_by_year applies the same per-county values to every
    month of that year (run_history fetches a full calendar year at a
    time, so a one-month test still needs values for all twelve).
    """
    def fake_download_file(url, dest_path, session=None, **kwargs):
        name = url.rsplit("/", 1)[-1]
        parts = name.replace("chirps-v3.0.", "").replace(".tif", "").split(".")
        year = int(parts[0])
        _write_raster(dest_path, fixture_values_by_year[year])
        return {"path": str(dest_path), "bytes": dest_path.stat().st_size, "sha256": "deadbeef", "skipped": False}
    return fake_download_file


def test_run_history_production_only(adm1_cache, production_month_values, tmp_path, monkeypatch):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")

    fixture_values = {1981: production_month_values}
    conn = db_module.connect(":memory:#test_chirps_history_prod_only")
    db_module.ensure_schema(conn)

    with patch.object(chirps.utils, "get_session", return_value=MagicMock()), \
         patch.object(chirps.utils, "download_file", side_effect=_mock_download(fixture_values)):
        result = chirps.run_history(conn=conn, start_year=1981, end_year=1981, workers=2, overlap_year=None)

    assert result["months_fetched"] == 12
    assert result["rows_written"] == 6 * 12
    assert "overlap_report_path" not in result

    rows = conn.execute(
        "SELECT admin_id, chirps_mm FROM monthly_indicator WHERE year = 1981 AND month = 1 ORDER BY admin_id"
    ).fetchall()
    by_id = dict(rows)
    for name, expected in production_month_values.items():
        assert by_id[CORRIDOR_ISO[name]] == pytest.approx(expected)


def test_run_history_rejects_bad_crs(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")

    def fake_download_bad_crs(url, dest_path, session=None, **kwargs):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        data = np.zeros((20, 120), dtype="float32")
        transform = from_origin(0, 1, 0.05, 0.05)
        with rasterio.open(
            dest_path, "w", driver="GTiff", height=20, width=120, count=1,
            dtype="float32", crs="EPSG:3857", transform=transform, nodata=-9999.0,
        ) as dst:
            dst.write(data, 1)
        return {"path": str(dest_path), "bytes": dest_path.stat().st_size, "sha256": "x", "skipped": False}

    conn = db_module.connect(":memory:#test_chirps_history_bad_crs")
    db_module.ensure_schema(conn)

    with patch.object(chirps.utils, "get_session", return_value=MagicMock()), \
         patch.object(chirps.utils, "download_file", side_effect=fake_download_bad_crs):
        with pytest.raises(ValueError, match="EPSG:4326"):
            chirps.run_history(conn=conn, start_year=1981, end_year=1981, workers=2, overlap_year=None)


def test_run_history_overlap_comparison_report(
    adm1_cache, production_month_values, overlap_month_values, tmp_path, monkeypatch
):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")
    monkeypatch.setattr(chirps, "OVERLAP_REPORT_PATH", tmp_path / "processed" / "chirps_overlap_report.csv")

    fixture_values = {1981: production_month_values, 2024: overlap_month_values}
    conn = db_module.connect(":memory:#test_chirps_history_overlap")
    db_module.ensure_schema(conn)
    _seed_county_table(conn)

    # Seed Route 1's (parquet) 2024 values (all 12 months, same per-county
    # pattern), as run_fastpath would have.
    parquet_2024 = {
        "Turkana": 20.0,    # matches overlap_month_values exactly -> within tolerance
        "Marsabit": 30.0,   # overlap says 50.0 -> (50-30)/50 = 40% -> exceeds tolerance
        "Wajir": 0.0,       # both zero -> within tolerance, relative_diff_pct 0.0
        "Mandera": 15.3,    # close to 15.0 -> within tolerance
        "Garissa": 8.2,
        "Isiolo": 12.1,
    }
    seed_rows = [
        {"indicator_id": str(uuid.uuid4()), "admin_id": CORRIDOR_ISO[name], "admin_level": "adm1",
         "year": 2024, "month": month, "chirps_mm": value, "data_through": True}
        for name, value in parquet_2024.items()
        for month in range(1, 13)
    ]
    db_module.upsert_rows("monthly_indicator", seed_rows, conn=conn)

    with patch.object(chirps.utils, "get_session", return_value=MagicMock()), \
         patch.object(chirps.utils, "download_file", side_effect=_mock_download(fixture_values)):
        result = chirps.run_history(
            conn=conn, start_year=1981, end_year=1981, workers=2, overlap_year=2024
        )

    assert result["overlap_rows"] == 6 * 12
    report_path = result["overlap_report_path"]

    with open(report_path, newline="") as f:
        report_rows_all = list(csv.DictReader(f))
    report_rows = {row["county"]: row for row in report_rows_all if row["month"] == "2024-01"}

    assert set(report_rows) == set(CORRIDOR)

    turkana = report_rows["Turkana"]
    assert turkana["within_tolerance"] == "True"
    assert float(turkana["rainfall_mm_parquet"]) == pytest.approx(20.0)
    assert float(turkana["rainfall_mm_official"]) == pytest.approx(20.0)

    marsabit = report_rows["Marsabit"]
    assert marsabit["within_tolerance"] == "False"
    assert "exceeds" in marsabit["note"] or marsabit["note"] != ""

    wajir = report_rows["Wajir"]
    assert wajir["within_tolerance"] == "True"
    assert float(wajir["relative_diff_pct"]) == pytest.approx(0.0)

    count_2024 = conn.execute(
        "SELECT COUNT(*) FROM monthly_indicator WHERE year = 2024"
    ).fetchone()[0]
    assert count_2024 == 6 * 12
    turkana_2024_jan = conn.execute(
        "SELECT chirps_mm FROM monthly_indicator WHERE admin_id = ? AND year = 2024 AND month = 1",
        [CORRIDOR_ISO["Turkana"]],
    ).fetchone()[0]
    assert turkana_2024_jan == pytest.approx(20.0)  # the parquet seed, unchanged by the comparison pull


def test_report_schema_matches_addendum(
    adm1_cache, production_month_values, overlap_month_values, tmp_path, monkeypatch
):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")
    monkeypatch.setattr(chirps, "OVERLAP_REPORT_PATH", tmp_path / "processed" / "chirps_overlap_report.csv")

    fixture_values = {1981: production_month_values, 2024: overlap_month_values}
    conn = db_module.connect(":memory:#test_chirps_history_report_schema")
    db_module.ensure_schema(conn)
    _seed_county_table(conn)

    seed_rows = [
        {"indicator_id": str(uuid.uuid4()), "admin_id": CORRIDOR_ISO[name], "admin_level": "adm1",
         "year": 2024, "month": month, "chirps_mm": 10.0, "data_through": True}
        for name in CORRIDOR
        for month in range(1, 13)
    ]
    db_module.upsert_rows("monthly_indicator", seed_rows, conn=conn)

    with patch.object(chirps.utils, "get_session", return_value=MagicMock()), \
         patch.object(chirps.utils, "download_file", side_effect=_mock_download(fixture_values)):
        result = chirps.run_history(
            conn=conn, start_year=1981, end_year=1981, workers=2, overlap_year=2024
        )

    with open(result["overlap_report_path"], newline="") as f:
        reader = csv.reader(f)
        header = next(reader)

    assert header == [
        "county", "month", "rainfall_mm_parquet", "rainfall_mm_official",
        "abs_diff_mm", "relative_diff_pct", "within_tolerance", "note",
    ]