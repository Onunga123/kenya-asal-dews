from __future__ import annotations

import uuid
from unittest.mock import MagicMock, patch

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import Point, Polygon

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
    rows.append({
        "shapeName": "Nairobi", "shapeISO": "KE-47", "shapeID": "RAWID47",
        "shapeGroup": "KEN", "shapeType": "ADM1", "geometry": _square(10, 0, 11, 1),
    })
    gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
    path = geom_dir / "geoBoundaries-KEN-ADM1.geojson"
    gdf.to_file(path, driver="GeoJSON")
    return path


def _make_parquet_rows_for_year(year, path):
    rows = []
    for i, name in enumerate(CORRIDOR):
        for month in range(1, 13):
            rows.append({
                "iso3": "KEN", "level": "ADM1", "shape_id": f"RAWID{i+1}",
                "shape_name": name, "month": f"{year}-{month:02d}",
                "rainfall_mm": 10.0 + i + month * 0.1, "normal_mm": 50.0,
                "anomaly_mm": -5.0, "percent_of_normal": 90.0,
                "area_km2": 1000.0, "area_inside_km2": 1000.0,
            })
    # one non-corridor Kenya county
    rows.append({
        "iso3": "KEN", "level": "ADM1", "shape_id": "RAWID47", "shape_name": "Nairobi",
        "month": f"{year}-01", "rainfall_mm": 5.0, "normal_mm": 20.0,
        "anomaly_mm": -1.0, "percent_of_normal": 80.0, "area_km2": 700.0, "area_inside_km2": 700.0,
    })
    # one non-Kenya country row (must be filtered out by iso3)
    rows.append({
        "iso3": "UGA", "level": "ADM1", "shape_id": "X1", "shape_name": "Kampala",
        "month": f"{year}-01", "rainfall_mm": 3.0, "normal_mm": 10.0,
        "anomaly_mm": -1.0, "percent_of_normal": 70.0, "area_km2": 300.0, "area_inside_km2": 300.0,
    })
    # a row outside CHIRPS\' 60N-60S coverage (ADR-001 V3), with NaN rainfall --
    # this must NOT trip validation, since we never use it (ADR-001 Section 4:
    # rainfall check is qualified "inside coverage"; confirmed live for
    # Norway/Russia/Iceland/Finland/Sweden and some Pacific micro-states).
    rows.append({
        "iso3": "NOR", "level": "ADM1", "shape_id": "X2", "shape_name": "Troms",
        "month": f"{year}-01", "rainfall_mm": float("nan"), "normal_mm": float("nan"),
        "anomaly_mm": float("nan"), "percent_of_normal": float("nan"),
        "area_km2": 25000.0, "area_inside_km2": 25000.0,
    })
    df = pd.DataFrame(rows)
    df.to_parquet(path)
    return df


def _mock_head(status_code):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = {"ETag": '"abc"', "Last-Modified": "Mon, 01 Jan 2024 00:00:00 GMT"}
    if status_code != 404:
        resp.raise_for_status = MagicMock()
    else:
        resp.raise_for_status = MagicMock()
    return resp


def test_run_fastpath_single_year(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")

    conn = db_module.connect(":memory:#test_chirps_fastpath_single_year")
    db_module.ensure_schema(conn)

    def fake_download_file(url, dest_path, session=None, **kwargs):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        year = int(url.rsplit("/", 1)[-1].replace(".parquet", ""))
        _make_parquet_rows_for_year(year, dest_path)
        return {"path": str(dest_path), "bytes": dest_path.stat().st_size, "sha256": "deadbeef", "skipped": False}

    session = MagicMock()
    def fake_head(url, timeout=None, allow_redirects=True):
        year = int(url.rsplit("/", 1)[-1].replace(".parquet", ""))
        return _mock_head(404 if year != 2024 else 200)
    session.head.side_effect = fake_head

    with patch.object(chirps.utils, "get_session", return_value=session), \
         patch.object(chirps.utils, "download_file", side_effect=fake_download_file):
        result = chirps.run_fastpath(conn=conn, end_year=2024)

    assert result["years_fetched"] == 1
    assert result["counties_found"] == 6
    assert result["rows_written"] == 72

    row = conn.execute(
        "SELECT chirps_mm FROM monthly_indicator WHERE admin_id = ? AND year = 2024 AND month = 1",
        [CORRIDOR_ISO["Turkana"]],
    ).fetchone()
    assert row[0] == pytest.approx(10.0 + 0 + 1 * 0.1)

    nairobi = conn.execute(
        "SELECT COUNT(*) FROM monthly_indicator WHERE admin_id = 'KE-47'"
    ).fetchone()[0]
    assert nairobi == 0

    manifest = chirps.json.loads(chirps.MANIFEST_PATH.read_text())
    assert len(manifest) == 1
    assert manifest[0]["route"] == "baobabtech_parquet"
    assert manifest[0]["role"] == "production"


def test_run_fastpath_stops_cleanly_on_future_404(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")

    conn = db_module.connect(":memory:#test_chirps_fastpath_future_404")
    db_module.ensure_schema(conn)

    def fake_download_file(url, dest_path, session=None, **kwargs):
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        year = int(url.rsplit("/", 1)[-1].replace(".parquet", ""))
        _make_parquet_rows_for_year(year, dest_path)
        return {"path": str(dest_path), "bytes": dest_path.stat().st_size, "sha256": "deadbeef", "skipped": False}

    session = MagicMock()
    def fake_head(url, timeout=None, allow_redirects=True):
        year = int(url.rsplit("/", 1)[-1].replace(".parquet", ""))
        return _mock_head(200 if year == 2024 else 404)
    session.head.side_effect = fake_head

    with patch.object(chirps.utils, "get_session", return_value=session), \
         patch.object(chirps.utils, "download_file", side_effect=fake_download_file):
        result = chirps.run_fastpath(conn=conn, end_year=2026)

    assert result["years_fetched"] == 1


def test_run_fastpath_raises_if_2024_baseline_missing(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(chirps, "RAW_CHIRPS_DIR", tmp_path / "chirps")
    monkeypatch.setattr(chirps, "MANIFEST_PATH", tmp_path / "chirps" / "manifest.json")

    conn = db_module.connect(":memory:#test_chirps_fastpath_missing_baseline")
    db_module.ensure_schema(conn)

    session = MagicMock()
    session.head.side_effect = lambda url, timeout=None, allow_redirects=True: _mock_head(404)

    with patch.object(chirps.utils, "get_session", return_value=session):
        with pytest.raises(ValueError, match="baseline"):
            chirps.run_fastpath(conn=conn, end_year=2024)


def _valid_df(year=2024):
    rows = []
    for i, name in enumerate(CORRIDOR):
        for month in range(1, 13):
            rows.append({
                "iso3": "KEN", "level": "ADM1", "shape_id": f"RAWID{i+1}",
                "shape_name": name, "month": f"{year}-{month:02d}",
                "rainfall_mm": 10.0, "normal_mm": 50.0, "anomaly_mm": -5.0,
                "percent_of_normal": 90.0, "area_km2": 1000.0, "area_inside_km2": 1000.0,
            })
    return pd.DataFrame(rows)


def test_validate_fastpath_schema_rejects_bad_schema():
    df = _valid_df().drop(columns=["area_km2"])
    with pytest.raises(ValueError, match="schema mismatch"):
        chirps._validate_fastpath_schema(df, 2024)


def test_validate_fastpath_frame_rejects_negative_rainfall():
    df = _valid_df()
    df.loc[0, "rainfall_mm"] = -1.0
    with pytest.raises(ValueError, match="invalid rainfall_mm"):
        chirps._validate_fastpath_frame(df, 2024)


def test_validate_fastpath_frame_rejects_duplicate_shape_month():
    df = _valid_df()
    dup = df.iloc[[0]].copy()
    df = pd.concat([df, dup], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        chirps._validate_fastpath_frame(df, 2024)

def test_validate_fastpath_frame_tolerates_nan_outside_kenya():
    """Regression test for the real finding in the live Baobabtech parquet:
    rows for countries outside CHIRPS\' 60N-60S coverage (Norway, Russia,
    etc.) carry NaN rainfall_mm and must not fail validation, because
    run_fastpath only ever passes the Kenya-ADM1 subset to this function.
    This test documents that the function itself still rejects NaN -- the
    tolerance comes from run_fastpath\'s filtering, not from loosening this
    check.
    """
    df = _valid_df()
    df.loc[0, "rainfall_mm"] = float("nan")
    with pytest.raises(ValueError, match="invalid rainfall_mm"):
        chirps._validate_fastpath_frame(df, 2024)
