"""Tests for src/ingestion/boundaries.py using small synthetic GeoDataFrames
(no network): parent-county spatial join, stable-id fallback, corridor
flagging, area/centroid arithmetic, and the sanity plot. The live network
fetch (_fetch_boundary/run against the real geoBoundaries API) is exercised
separately against the Handoff's acceptance target (290 ADM2; six ADM1),
not re-created here with mocks.
"""
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from src.ingestion import boundaries


def _square(x0, y0, x1, y1):
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


@pytest.fixture
def adm1_gdf():
    return gpd.GeoDataFrame(
        {
            "shapeName": ["Turkana", "Nairobi"],
            "shapeISO": ["KE-30", "KE-47"],
            "shapeID": ["1", "2"],
        },
        geometry=[_square(0, 0, 1, 1), _square(2, 0, 3, 1)],
        crs="EPSG:4326",
    )


@pytest.fixture
def adm2_gdf():
    return gpd.GeoDataFrame(
        {
            "shapeName": ["Turkana Central", "Turkana North", "Westlands", "Nowhere"],
            # Kenya's ADM2 level has no ISO 3166-2 code in practice -- modelled
            # here as empty strings, exercising the shapeID fallback.
            "shapeISO": ["", "", "", ""],
            "shapeID": ["101", "102", "201", "999"],
        },
        geometry=[
            _square(0.1, 0.1, 0.4, 0.4),   # inside Turkana
            _square(0.5, 0.5, 0.9, 0.9),   # inside Turkana
            _square(2.1, 0.1, 2.9, 0.9),   # inside Nairobi
            _square(10.0, 10.0, 10.1, 10.1),  # inside neither
        ],
        crs="EPSG:4326",
    )


def test_shape_id_prefers_iso_then_falls_back():
    assert boundaries._shape_id({"shapeISO": "KE-30", "shapeID": "1"}) == "KE-30"
    assert boundaries._shape_id({"shapeISO": "", "shapeID": "101"}) == "101"
    assert boundaries._shape_id({"shapeISO": None, "shapeID": "101"}) == "101"


def test_build_county_rows_centroid_pcode_and_corridor_flag(adm1_gdf):
    rows = boundaries.build_county_rows(adm1_gdf)
    by_name = {r["adm1_name"]: r for r in rows}

    turkana = by_name["Turkana"]
    assert turkana["county_id"] == "KE-30"
    assert turkana["adm1_pcode"] == "KE-30"
    assert turkana["is_corridor"] is True
    # centroid of the unit square (0,0)-(1,1) is near (0.5, 0.5)
    assert turkana["centroid_lon"] == pytest.approx(0.5, abs=0.05)
    assert turkana["centroid_lat"] == pytest.approx(0.5, abs=0.05)

    nairobi = by_name["Nairobi"]
    assert nairobi["is_corridor"] is False


def test_build_county_rows_corridor_set_is_exact(adm1_gdf):
    rows = boundaries.build_county_rows(adm1_gdf)
    corridor_names = {r["adm1_name"] for r in rows if r["is_corridor"]}
    assert corridor_names == {"Turkana"}  # Nairobi is not one of the six


def test_assign_parent_county_matches_by_containment(adm1_gdf, adm2_gdf):
    result = boundaries.assign_parent_county(adm2_gdf, adm1_gdf)
    names_to_county = dict(zip(result["shapeName"], result["county_id"]))

    assert names_to_county["Turkana Central"] == "KE-30"
    assert names_to_county["Turkana North"] == "KE-30"
    assert names_to_county["Westlands"] == "KE-47"


def test_assign_parent_county_drops_unmatched_without_crashing(adm1_gdf, adm2_gdf):
    result = boundaries.assign_parent_county(adm2_gdf, adm1_gdf)
    # "Nowhere" falls inside no ADM1 polygon and must be excluded, not
    # written with a null or guessed county_id (county_id is NOT NULL).
    assert "Nowhere" not in set(result["shapeName"])
    assert len(result) == 3


def test_build_subcounty_rows_ids_and_positive_area(adm1_gdf, adm2_gdf):
    matched = boundaries.assign_parent_county(adm2_gdf, adm1_gdf)
    rows = boundaries.build_subcounty_rows(matched)
    by_name = {r["adm2_name"]: r for r in rows}

    tc = by_name["Turkana Central"]
    assert tc["subcounty_id"] == "101"  # ISO empty -> falls back to shapeID
    assert tc["county_id"] == "KE-30"
    assert tc["adm2_pcode"] is None
    assert tc["area_km2"] > 0

    assert len(rows) == 3  # "Nowhere" excluded upstream


def test_save_sanity_plot_writes_a_file(adm1_gdf, adm2_gdf, tmp_path):
    out = tmp_path / "figures" / "sanity.png"
    result = boundaries.save_sanity_plot(adm1_gdf, adm2_gdf, path=out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0