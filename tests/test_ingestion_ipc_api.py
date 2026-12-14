from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock, patch

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from src import db as db_module
from src.geospatial import mapping
from src.ingestion import boundaries, ipc_api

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


def _feature(title, aar_id, anl_id, ipc_period, overall_phase, phases, population_min=None,
             population_percentage_min=None, geom_type="Polygon", county_index=0):
    est_pop = sum(phases)
    coords_square = [[county_index, 0], [county_index + 1, 0], [county_index + 1, 1], [county_index, 1], [county_index, 0]]
    geometry = (
        {"type": "Point", "coordinates": [county_index + 0.5, 0.5]}
        if geom_type == "Point"
        else {"type": "Polygon", "coordinates": [coords_square]}
    )
    props = {
        "aar_id": aar_id, "anl_id": anl_id, "title": title, "ipc_period": ipc_period,
        "overall_phase": overall_phase, "estimated_population": str(est_pop),
        "phase1_population": phases[0], "phase1_percent": round(phases[0] / est_pop, 4),
        "phase2_population": phases[1], "phase2_percent": round(phases[1] / est_pop, 4),
        "phase3_population": phases[2], "phase3_percent": round(phases[2] / est_pop, 4),
        "phase4_population": phases[3], "phase4_percent": round(phases[3] / est_pop, 4),
        "phase5_population": phases[4], "phase5_percent": round(phases[4] / est_pop, 4),
        "population_min": str(population_min) if population_min is not None else None,
        "population_percentage_min": population_percentage_min,
        "population_phase_worse": None, "population_percentage_phase_worse": None,
        "prolonged_crisis": False, "confidence_level": 2,
    }
    return {"type": "Feature", "geometry": geometry, "properties": props}


def _feature_collection(features):
    return {"type": "FeatureCollection", "features": features}


def _not_yet_classified_feature(title, aar_id, anl_id, ipc_period, estimated_population,
                                 county_index=0):
    """Reproduces the confirmed live shape (13 Dec 2026, analysis 33434319,
    area \'Elgeyo-Marakwet\', aar_id 33434380): a known estimated_population
    with every phase population at 0, population_min \'0\', empty
    justification, and the grey \'not yet classified\' color #ddd -- distinct
    from the real phase 1-5 colour ramp. overall_phase is 0, not 1-5.
    """
    coords_square = [[county_index, 0], [county_index + 1, 0], [county_index + 1, 1], [county_index, 1], [county_index, 0]]
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [coords_square]},
        "properties": {
            "aar_id": aar_id, "anl_id": anl_id, "title": title, "ipc_period": ipc_period,
            "overall_phase": 0, "estimated_population": str(estimated_population),
            "phase1_population": 0, "phase1_percent": 0, "phase1_color": "#CCFFCC",
            "phase2_population": 0, "phase2_percent": 0, "phase2_color": "#FAE61E",
            "phase3_population": 0, "phase3_percent": 0, "phase3_color": "#E67800",
            "phase4_population": 0, "phase4_percent": 0, "phase4_color": "#C80000",
            "phase5_population": 0, "phase5_percent": 0, "phase5_color": "#640000",
            "population_min": "0", "population_percentage_min": "0",
            "population_phase_worse": None, "population_percentage_phase_worse": None,
            "justification": "", "prolonged_crisis": True, "confidence_level": 2,
            "color": "#ddd",
        },
    }


def _seed_county_table(conn):
    rows = [
        {"county_id": CORRIDOR_ISO[name], "adm1_name": name, "adm1_pcode": CORRIDOR_ISO[name],
         "centroid_lat": 0.0, "centroid_lon": 0.0, "is_corridor": True}
        for name in CORRIDOR
    ]
    db_module.upsert_rows("county", rows, conn=conn)


# ---------------------------------------------------------------------------
# validate_response
# ---------------------------------------------------------------------------

def test_validate_response_accepts_real_shaped_feature():
    feat = _feature("Turkana", "2638", "87143439", "C", 3, [161100, 537000, 268500, 107400, 0],
                     population_min=375900, population_percentage_min=0.35)
    fc = _feature_collection([feat])
    valid, quarantined = ipc_api.validate_response(fc, context="test")
    assert len(valid) == 1
    assert quarantined == []


def test_validate_response_accepts_point_geometry():
    feat = _feature("Kakuma", "9001", "87143439", "C", 3, [1000, 2000, 1000, 500, 0],
                     geom_type="Point")
    fc = _feature_collection([feat])
    valid, quarantined = ipc_api.validate_response(fc, context="test")
    assert len(valid) == 1


def test_validate_response_quarantines_bad_overall_phase():
    feat = _feature("Turkana", "2638", "87143439", "C", 9, [161100, 537000, 268500, 107400, 0])
    good = _feature("Marsabit", "2639", "87143439", "C", 3, [100, 200, 300, 0, 0])
    fc = _feature_collection([good] * 20 + [feat])
    valid, quarantined = ipc_api.validate_response(fc, context="test")
    assert len(quarantined) == 1
    assert "overall_phase invalid" in quarantined[0]["reasons"][0]
    assert len(valid) == 20


def test_validate_response_fails_loudly_over_5pct_quarantined():
    bad = _feature("Turkana", "2638", "87143439", "C", 9, [161100, 537000, 268500, 107400, 0])
    good = _feature("Marsabit", "2639", "87143439", "C", 3, [100, 200, 300, 0, 0])
    fc = _feature_collection([good] * 5 + [bad] * 2)  # 2/7 = 28% quarantined
    with pytest.raises(ValueError, match="quarantined"):
        ipc_api.validate_response(fc, context="test")


def test_validate_response_accepts_overall_phase_zero_not_yet_classified():
    """Regression test for the real finding: analysis 33434319\'s
    \'Elgeyo-Marakwet\' area has overall_phase 0 (not 1-5) with a known
    estimated_population and all-zero phase populations -- this is IPC\'s
    own \'not yet classified\' marker, not a data error, and must not be
    quarantined, nor trip the phase-sum-vs-estimated_population check.
    """
    feat = _not_yet_classified_feature("Elgeyo-Marakwet", "33434380", "33434319", "C", 495239)
    good = _feature("Baringo", "33434347", "33434319", "C", 3, [293333, 220000, 220000, 0, 0],
                     population_min=220000, population_percentage_min=0.3)
    fc = _feature_collection([good] * 20 + [feat])
    valid, quarantined = ipc_api.validate_response(fc, context="test")
    assert quarantined == []
    assert len(valid) == 21


def test_validate_response_rejects_mismatched_phase_sum():
    feat = _feature("Turkana", "2638", "87143439", "C", 3, [100, 100, 100, 100, 100])
    feat["properties"]["estimated_population"] = "999999"  # doesn't match sum of 500
    good = _feature("Marsabit", "2639", "87143439", "C", 3, [100, 200, 300, 0, 0])
    fc = _feature_collection([good] * 20 + [feat])
    valid, quarantined = ipc_api.validate_response(fc, context="test")
    assert len(quarantined) == 1
    assert any("sum to" in r for r in quarantined[0]["reasons"])


# ---------------------------------------------------------------------------
# clean_and_transform
# ---------------------------------------------------------------------------

def test_clean_and_transform_maps_phase3_worse_from_population_min():
    feat = _feature("Turkana", "2638", "87143439", "C", 3, [161100, 537000, 268500, 107400, 0],
                     population_min=375900, population_percentage_min=0.35)
    analysis = {"id": "87143439", "year": 2026}
    county_lookup = {"2638": "KE-01"}
    rows, pending = ipc_api.clean_and_transform([feat], analysis, county_lookup, "2026-12-13 00:00:00", "SRC1")
    assert pending == []
    assert len(rows) == 1
    row = rows[0]
    assert row["phase3_worse_population"] == 375900
    assert row["phase3_worse_percentage"] == pytest.approx(0.35)
    assert row["risk_of_famine"] is None
    assert row["from_date"] is None and row["to_date"] is None
    assert row["year"] == 2026
    assert row["county_id"] == "KE-01"


def test_clean_and_transform_maps_overall_phase_zero_to_null():
    """ipc_observation.overall_phase is CHECK (BETWEEN 1 AND 5); a real
    overall_phase of 0 (\'not yet classified\') must be written as NULL, not
    0, so the row still satisfies that constraint.
    """
    feat = _not_yet_classified_feature("Elgeyo-Marakwet", "33434380", "33434319", "C", 495239)
    analysis = {"id": "33434319", "year": 2023}
    county_lookup = {"33434380": "KE-01"}
    rows, pending = ipc_api.clean_and_transform([feat], analysis, county_lookup, "2026-12-13 00:00:00", "SRC1")
    assert pending == []
    assert len(rows) == 1
    assert rows[0]["overall_phase"] is None
    assert rows[0]["estimated_population"] == 495239
    assert rows[0]["phase_1_population"] == 0


def test_clean_and_transform_dedupes_on_area_analysis_period():
    feat = _feature("Turkana", "2638", "87143439", "C", 3, [100, 100, 100, 100, 100])
    analysis = {"id": "87143439", "year": 2026}
    rows, _ = ipc_api.clean_and_transform([feat, feat], analysis, {"2638": "KE-01"}, "now", "SRC1")
    assert len(rows) == 1


def test_clean_and_transform_routes_unmapped_areas_to_pending():
    feat = _feature("Dadaab", "9999", "87143439", "C", 3, [100, 100, 100, 100, 100])
    analysis = {"id": "87143439", "year": 2026}
    rows, pending = ipc_api.clean_and_transform([feat], analysis, {}, "now", "SRC1")
    assert rows == []
    assert len(pending) == 1
    assert pending[0]["ipc_area_id"] == "9999"
    assert pending[0]["geometry"] is not None


# ---------------------------------------------------------------------------
# run() end to end, network + cache mocked
# ---------------------------------------------------------------------------

def test_run_end_to_end_with_mocked_client(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(ipc_api, "IPC_CACHE_DIR", tmp_path / "external" / "ipc")

    analyses = [{"id": "AN1", "title": "Kenya - test", "year": 2026, "condition": "A",
                 "created": "2026-07-01", "modified": "2026-07-01"}]

    fc_c = _feature_collection([
        _feature("Turkana", "A1", "AN1", "C", 3, [100, 200, 300, 50, 0], population_min=350,
                 population_percentage_min=0.53, county_index=0),
        _feature("Marsabit", "A2", "AN1", "C", 2, [50, 100, 20, 0, 0], population_min=20,
                 population_percentage_min=0.12, county_index=1),
    ])
    fc_p = _feature_collection([
        _feature("Turkana", "A1", "AN1", "P", 2, [120, 220, 260, 50, 0], population_min=310,
                 population_percentage_min=0.47, county_index=0),
    ])

    with patch.object(ipc_api.IpcClient, "list_analyses", return_value=analyses), \
         patch.object(ipc_api.IpcClient, "fetch_areas", side_effect=lambda aid, period: {"C": fc_c, "P": fc_p}.get(period)):
        conn = db_module.connect(":memory:#test_ipc_run_e2e")
        db_module.ensure_schema(conn)
        _seed_county_table(conn)
        result = ipc_api.run(conn=conn, key="fake-key", mapping_path=tmp_path / "admin_mapping.csv")

    assert result["analyses_fetched"] == 1
    assert result["area_pulls"] == 2
    assert result["rows_written"] == 3  # Turkana C, Marsabit C, Turkana P
    assert result["cache_used"] is False
    assert result["unmatched_areas"] == 0

    rows = conn.execute(
        "SELECT county_id, period, overall_phase FROM ipc_observation ORDER BY county_id, period"
    ).fetchall()
    assert rows == [
        (CORRIDOR_ISO["Turkana"], "C", 3),
        (CORRIDOR_ISO["Turkana"], "P", 2),
        (CORRIDOR_ISO["Marsabit"], "C", 2),
    ]

    # cache was written
    cache_dirs = list((tmp_path / "external" / "ipc").iterdir())
    assert len(cache_dirs) == 1
    assert (cache_dirs[0] / "manifest.json").exists()


def test_run_cache_first_skips_network_when_fresh(adm1_cache, tmp_path, monkeypatch):
    cache_root = tmp_path / "external" / "ipc"
    monkeypatch.setattr(ipc_api, "IPC_CACHE_DIR", cache_root)

    analyses = [{"id": "AN1", "title": "Kenya - test", "year": 2026, "condition": "A"}]
    fc_c = _feature_collection([
        _feature("Turkana", "A1", "AN1", "C", 3, [100, 200, 300, 50, 0], population_min=350,
                 population_percentage_min=0.53, county_index=0),
    ])
    import datetime as dt
    cache_dir = cache_root / "20261201T000000Z"
    cache_dir.mkdir(parents=True)
    (cache_dir / "analyses.json").write_text(json.dumps(analyses))
    (cache_dir / "areas_AN1_C.json").write_text(json.dumps(fc_c))
    (cache_dir / "manifest.json").write_text(json.dumps({
        "fetched_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }))

    with patch.object(ipc_api.IpcClient, "list_analyses") as mock_list:
        conn = db_module.connect(":memory:#test_ipc_cache_first")
        db_module.ensure_schema(conn)
        _seed_county_table(conn)
        result = ipc_api.run(conn=conn, key="fake-key", cache_ttl_days=30, mapping_path=tmp_path / "admin_mapping.csv")
        mock_list.assert_not_called()

    assert result["cache_used"] is True
    assert result["rows_written"] == 1


def test_run_falls_back_to_cache_on_auth_error(adm1_cache, tmp_path, monkeypatch):
    cache_root = tmp_path / "external" / "ipc"
    monkeypatch.setattr(ipc_api, "IPC_CACHE_DIR", cache_root)

    analyses = [{"id": "AN1", "title": "Kenya - test", "year": 2026, "condition": "A"}]
    fc_c = _feature_collection([
        _feature("Turkana", "A1", "AN1", "C", 3, [100, 200, 300, 50, 0], population_min=350,
                 population_percentage_min=0.53, county_index=0),
    ])
    import datetime as dt
    cache_dir = cache_root / "20260101T000000Z"
    cache_dir.mkdir(parents=True)
    (cache_dir / "analyses.json").write_text(json.dumps(analyses))
    (cache_dir / "areas_AN1_C.json").write_text(json.dumps(fc_c))
    (cache_dir / "manifest.json").write_text(json.dumps({
        "fetched_at": "2026-01-01T00:00:00Z",  # stale, past any reasonable TTL
    }))

    with patch.object(ipc_api.IpcClient, "list_analyses", side_effect=ipc_api.IpcAuthError("401")):
        conn = db_module.connect(":memory:#test_ipc_auth_fallback")
        db_module.ensure_schema(conn)
        _seed_county_table(conn)
        result = ipc_api.run(conn=conn, key="fake-key", cache_ttl_days=1, mapping_path=tmp_path / "admin_mapping.csv")

    assert result["cache_used"] is True
    assert result["fetch_error"] is not None
    assert result["rows_written"] == 1


def test_run_raises_when_no_key_and_no_cache(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(ipc_api, "IPC_CACHE_DIR", tmp_path / "external" / "ipc")
    # run()'s own fallback is `key = key if key is not None else _ENV_IPC_API_KEY`,
    # so passing key=None alone is not enough to simulate "no key configured" --
    # on a machine whose .env actually has a real IPC_API_KEY, that fallback would
    # substitute it and this test would silently make a real live API call. Patch
    # the module's env-sourced constant itself so "no key" is genuinely isolated
    # from whatever is in the real environment, with no change to run()'s own
    # fallback behaviour.
    monkeypatch.setattr(ipc_api, "_ENV_IPC_API_KEY", None)
    conn = db_module.connect(":memory:#test_ipc_no_key_no_cache")
    with pytest.raises(ValueError, match="IPC_API_KEY"):
        ipc_api.run(conn=conn, key=None, mapping_path=tmp_path / "admin_mapping.csv")


def test_run_flags_conflict_between_county_and_subarea(adm1_cache, tmp_path, monkeypatch):
    monkeypatch.setattr(ipc_api, "IPC_CACHE_DIR", tmp_path / "external" / "ipc")

    analyses = [{"id": "AN1", "title": "Kenya - test", "year": 2026, "condition": "A"}]
    fc_c = _feature_collection([
        _feature("Turkana", "A1", "AN1", "C", 3, [100, 200, 300, 50, 0], population_min=350,
                 population_percentage_min=0.53, county_index=0),
        _feature("Kakuma", "A2", "AN1", "C", 3, [10, 20, 30, 5, 0], population_min=35,
                 population_percentage_min=0.5, county_index=0, geom_type="Point"),
    ])

    with patch.object(ipc_api.IpcClient, "list_analyses", return_value=analyses), \
         patch.object(ipc_api.IpcClient, "fetch_areas", side_effect=lambda aid, period: fc_c if period == "C" else None):
        conn = db_module.connect(":memory:#test_ipc_conflict")
        db_module.ensure_schema(conn)
        _seed_county_table(conn)
        result = ipc_api.run(conn=conn, key="fake-key", mapping_path=tmp_path / "admin_mapping.csv")

    assert result["rows_written"] == 2
    assert CORRIDOR_ISO["Turkana"] in result["conflicts"]
    assert set(result["conflicts"][CORRIDOR_ISO["Turkana"]]) == {"Turkana", "Kakuma"}