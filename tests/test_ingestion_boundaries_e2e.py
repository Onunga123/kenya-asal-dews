"""End-to-end wiring test for boundaries.run(), with the network mocked out
(the API record call and the GeoJSON download), against a real in-memory
DuckDB. Separate from test_ingestion_boundaries.py so the unit tests for
individual helper functions stay uncluttered by mocking plumbing.
"""
import json
from unittest.mock import MagicMock, patch

import geopandas as gpd
import pytest
from shapely.geometry import Polygon

from src import db as db_module
from src.ingestion import boundaries


def _square(x0, y0, x1, y1):
    return Polygon([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def _write_geojson(path, names, isos, ids, geoms):
    gdf = gpd.GeoDataFrame(
        {"shapeName": names, "shapeISO": isos, "shapeID": ids}, geometry=geoms, crs="EPSG:4326"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    gdf.to_file(path, driver="GeoJSON")


def test_run_end_to_end_with_mocked_network(tmp_path, monkeypatch):
    adm1_path = tmp_path / "geoBoundaries-KEN-ADM1.geojson"
    adm2_path = tmp_path / "geoBoundaries-KEN-ADM2.geojson"

    _write_geojson(
        adm1_path,
        ["Turkana", "Nairobi"],
        ["KE-30", "KE-47"],
        ["1", "2"],
        [_square(0, 0, 1, 1), _square(2, 0, 3, 1)],
    )
    _write_geojson(
        adm2_path,
        ["Turkana Central", "Westlands"],
        ["", ""],
        ["101", "201"],
        [_square(0.1, 0.1, 0.4, 0.4), _square(2.1, 0.1, 2.9, 0.9)],
    )

    monkeypatch.setattr(boundaries, "RAW_GEOMETRY_DIR", tmp_path)
    monkeypatch.setattr(boundaries, "SANITY_PLOT_PATH", tmp_path / "figures" / "sanity.png")

    api_records = {
        "ADM1": {"gjDownloadURL": "https://example.com/adm1.geojson", "boundaryLicense": "CC BY 4.0"},
        "ADM2": {"gjDownloadURL": "https://example.com/adm2.geojson", "boundaryLicense": "CC BY 4.0"},
    }

    def fake_fetch(url, session=None, **kwargs):
        adm = "ADM1" if "ADM1" in url or url.endswith("adm1.geojson") else "ADM2"
        resp = MagicMock()
        resp.json.return_value = api_records[adm]
        return resp

    def fake_download_file(url, dest_path, session=None, **kwargs):
        # The fixtures are already at the destination paths; just report success.
        return {"path": str(dest_path), "bytes": 100, "sha256": "deadbeef", "skipped": False}

    conn = db_module.connect(":memory:#test_boundaries_e2e")
    db_module.ensure_schema(conn)

    with patch.object(boundaries.utils, "fetch", side_effect=fake_fetch), \
         patch.object(boundaries.utils, "download_file", side_effect=fake_download_file):
        counts = boundaries.run(conn=conn)

    assert counts["adm1_count"] == 2
    assert counts["adm2_count"] == 2
    assert counts["adm2_matched"] == 2
    assert counts["corridor_count"] == 1  # Turkana only

    counties = conn.execute("SELECT county_id, adm1_name, is_corridor FROM county ORDER BY county_id").fetchall()
    assert ("KE-30", "Turkana", True) in counties
    assert ("KE-47", "Nairobi", False) in counties

    subs = conn.execute("SELECT subcounty_id, county_id, adm2_name FROM sub_county ORDER BY subcounty_id").fetchall()
    assert ("101", "KE-30", "Turkana Central") in subs
    assert ("201", "KE-47", "Westlands") in subs

    provenance = conn.execute("SELECT dataset_name FROM dataset_source ORDER BY dataset_name").fetchall()
    assert ("geoBoundaries_KEN_ADM1",) in provenance
    assert ("geoBoundaries_KEN_ADM2",) in provenance

    assert (tmp_path / "figures" / "sanity.png").exists()