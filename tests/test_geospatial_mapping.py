from __future__ import annotations

import csv

import geopandas as gpd
import pytest
from shapely.geometry import Point, Polygon

from src.geospatial import mapping
from src.ingestion import boundaries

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


def test_match_areas_exact_title_match(adm1_cache, tmp_path):
    areas = [
        {"ipc_area_title": "Turkana", "ipc_area_id": "A1", "anl_id": "AN1", "geometry": None},
        {"ipc_area_title": "Marsabit County", "ipc_area_id": "A2", "anl_id": "AN1", "geometry": None},
    ]
    result = mapping.match_areas(areas, mapping_path=tmp_path / "admin_mapping.csv")
    assert result["mapping"] == {"A1": CORRIDOR_ISO["Turkana"], "A2": CORRIDOR_ISO["Marsabit"]}
    assert result["unmatched"] == []
    assert result["conflicts"] == {}

    with open(tmp_path / "admin_mapping.csv", newline="") as f:
        rows = {row["ipc_area_id"]: row for row in csv.DictReader(f)}
    assert rows["A1"]["match_method"] == "title"
    assert rows["A2"]["match_method"] == "title"
    assert rows["A2"]["adm1_pcode"] == CORRIDOR_ISO["Marsabit"]


def test_match_areas_centroid_fallback(adm1_cache, tmp_path):
    # Point squarely inside Wajir's square (index 2: x in [2,3], y in [0,1]), titled oddly
    areas = [
        {"ipc_area_title": "Wajir Sub-Area Z", "ipc_area_id": "A3", "anl_id": "AN1",
         "geometry": Point(2.5, 0.5)},
    ]
    result = mapping.match_areas(areas, mapping_path=tmp_path / "admin_mapping.csv")
    assert result["mapping"] == {"A3": CORRIDOR_ISO["Wajir"]}
    with open(tmp_path / "admin_mapping.csv", newline="") as f:
        rows = {row["ipc_area_id"]: row for row in csv.DictReader(f)}
    assert rows["A3"]["match_method"] == "centroid"


def test_match_areas_unmatched_goes_to_report_not_mapping(adm1_cache, tmp_path):
    areas = [
        {"ipc_area_title": "Nairobi", "ipc_area_id": "A4", "anl_id": "AN1", "geometry": None},
    ]
    result = mapping.match_areas(areas, mapping_path=tmp_path / "admin_mapping.csv")
    assert result["mapping"] == {}
    assert len(result["unmatched"]) == 1
    assert result["unmatched"][0]["ipc_area_id"] == "A4"

    with open(tmp_path / "admin_mapping.csv", newline="") as f:
        rows = {row["ipc_area_id"]: row for row in csv.DictReader(f)}
    assert rows["A4"]["county_id"] == ""
    assert rows["A4"]["match_method"] == ""


def test_match_areas_flags_conflict_when_two_titles_resolve_to_same_county(adm1_cache, tmp_path):
    # Simulates the real Turkana/Kakuma/Kalobeyei finding: a sub-area whose
    # centroid falls inside Turkana's polygon, alongside Turkana's own
    # title-matched entry.
    areas = [
        {"ipc_area_title": "Turkana", "ipc_area_id": "A5", "anl_id": "AN1", "geometry": None},
        {"ipc_area_title": "Kakuma", "ipc_area_id": "A6", "anl_id": "AN1",
         "geometry": Point(0.5, 0.5)},  # inside Turkana's square (index 0)
    ]
    result = mapping.match_areas(areas, mapping_path=tmp_path / "admin_mapping.csv")
    assert result["mapping"]["A5"] == CORRIDOR_ISO["Turkana"]
    assert result["mapping"]["A6"] == CORRIDOR_ISO["Turkana"]
    assert result["conflicts"] == {CORRIDOR_ISO["Turkana"]: ["Kakuma", "Turkana"]}


def test_match_areas_respects_existing_human_reviewed_mapping(adm1_cache, tmp_path):
    mapping_path = tmp_path / "admin_mapping.csv"
    # A human has already reviewed and mapped this area to Isiolo, overriding
    # whatever title/centroid matching would otherwise produce.
    with open(mapping_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=mapping.MAPPING_COLUMNS)
        writer.writeheader()
        writer.writerow({
            "ipc_area_title": "Some Odd Title", "ipc_area_id": "A7", "anl_id": "AN1",
            "county_id": CORRIDOR_ISO["Isiolo"], "adm1_pcode": CORRIDOR_ISO["Isiolo"],
            "match_method": "manual", "mapped_at": "2026-01-01 00:00:00",
        })

    areas = [{"ipc_area_title": "Some Odd Title", "ipc_area_id": "A7", "anl_id": "AN1", "geometry": None}]
    result = mapping.match_areas(areas, mapping_path=mapping_path)
    assert result["mapping"] == {"A7": CORRIDOR_ISO["Isiolo"]}

    with open(mapping_path, newline="") as f:
        rows = {row["ipc_area_id"]: row for row in csv.DictReader(f)}
    assert rows["A7"]["match_method"] == "manual"  # untouched, not overwritten


def test_match_areas_re_resolves_previously_unmatched_area(adm1_cache, tmp_path):
    mapping_path = tmp_path / "admin_mapping.csv"
    with open(mapping_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=mapping.MAPPING_COLUMNS)
        writer.writeheader()
        writer.writerow({
            "ipc_area_title": "Mandera", "ipc_area_id": "A8", "anl_id": "AN1",
            "county_id": "", "adm1_pcode": "", "match_method": "", "mapped_at": "2026-01-01 00:00:00",
        })

    areas = [{"ipc_area_title": "Mandera", "ipc_area_id": "A8", "anl_id": "AN2", "geometry": None}]
    result = mapping.match_areas(areas, mapping_path=mapping_path)
    assert result["mapping"] == {"A8": CORRIDOR_ISO["Mandera"]}