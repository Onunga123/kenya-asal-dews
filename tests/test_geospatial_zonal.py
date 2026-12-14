"""Tests for src/geospatial/zonal.py against a known-value raster fixture,
per the Handoff's stated minimum: "known-value raster fixture returns
expected means." Also covers valid-pixel-count exclusion of nodata, the
pixel-centre rule (all_touched=False), and the id/geometry length guard.
"""
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from src.geospatial import zonal


@pytest.fixture
def raster_fixture(tmp_path):
    """A 10x10 grid, 1-degree pixels, origin (0,10) (north-up), covering
    x:[0,10], y:[0,10]. Value at row r, col c is r*10 + c, except one cell
    set to CHIRPS nodata (-9999) to exercise valid-pixel exclusion.
    """
    data = np.zeros((10, 10), dtype="float32")
    for r in range(10):
        for c in range(10):
            data[r, c] = r * 10 + c
    data[4, 2] = zonal.CHIRPS_NODATA  # one nodata cell inside the test polygon below

    path = tmp_path / "fixture.tif"
    transform = from_origin(0, 10, 1, 1)
    with rasterio.open(
        path, "w", driver="GTiff", height=10, width=10, count=1,
        dtype="float32", crs="EPSG:4326", transform=transform,
        nodata=zonal.CHIRPS_NODATA,
    ) as dst:
        dst.write(data, 1)
    return path, data


def test_polygon_mean_matches_known_values_excluding_nodata(raster_fixture):
    path, data = raster_fixture
    # Covers rows 4-5, cols 0-4 (pixel centres at x in {0.5..4.5}, y in {4.5,5.5}).
    poly = box(0, 4, 5, 6)

    result = zonal.polygon_mean(path, [poly], ["unit_a"])

    covered = data[4:6, 0:5]
    valid = covered[covered != zonal.CHIRPS_NODATA]
    expected_mean = float(valid.mean())
    expected_count = int(valid.size)

    assert result["unit_a"]["count"] == expected_count
    assert result["unit_a"]["mean"] == pytest.approx(expected_mean)


def test_polygon_mean_pixel_centre_rule_excludes_partial_overlap(raster_fixture):
    path, data = raster_fixture
    # A sliver covering only 0.1 degree into row 0 / col 0: no pixel centre
    # (0.5, 9.5) falls inside it, so all_touched=False must return count 0.
    sliver = box(0, 9.9, 0.1, 10)

    result = zonal.polygon_mean(path, [sliver], ["sliver"])
    assert result["sliver"]["count"] == 0
    assert result["sliver"]["mean"] is None


def test_polygon_mean_batches_multiple_units(raster_fixture):
    path, data = raster_fixture
    poly_top = box(0, 9, 10, 10)     # row 0 only, all 10 columns, no nodata
    poly_mid = box(0, 4, 5, 6)       # rows 4-5, cols 0-4, includes the nodata cell

    result = zonal.polygon_mean(path, [poly_top, poly_mid], ["top", "mid"])

    assert result["top"]["count"] == 10
    assert result["top"]["mean"] == pytest.approx(float(data[0, :].mean()))
    assert result["mid"]["count"] == 9  # 10 cells minus the one nodata cell


def test_polygon_mean_rejects_mismatched_lengths(raster_fixture):
    path, _ = raster_fixture
    with pytest.raises(ValueError):
        zonal.polygon_mean(path, [box(0, 0, 1, 1)], ["a", "b"])


def test_polygon_mean_rejects_duplicate_ids(raster_fixture):
    path, _ = raster_fixture
    with pytest.raises(ValueError):
        zonal.polygon_mean(path, [box(0, 0, 1, 1), box(1, 1, 2, 2)], ["a", "a"])