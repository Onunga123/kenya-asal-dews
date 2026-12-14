"""Zonal (raster) statistics: pixel-centre polygon means over admin units.

Handoff spec (~line 482, Table 18 Order 5): open a COG/GeoTIFF, mask by
polygon with the pixel-centre rule (all_touched=False), return the mean and
the valid-pixel count, batched over admin units. Function polygon_mean().
Depends on rasterio + rasterstats (Handoff Table 7).

Nodata is always set explicitly to -9999 regardless of what a file's own
tags say (ADR-001 Section 3: V8 found the Africa TIFF's nodata tag
unconfirmed at the time of writing; -9999 is CHIRPS documented nodata
value, so it is passed explicitly rather than trusted from the file).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from rasterstats import zonal_stats

CHIRPS_NODATA = -9999.0


def polygon_mean(
    raster_path: str | Path,
    geometries: Sequence[Any],
    ids: Sequence[str],
    nodata: float = CHIRPS_NODATA,
) -> dict[str, dict[str, Any]]:
    """Zonal mean and valid-pixel count for each (id, geometry) pair against
    raster_path, using the pixel-centre rule (all_touched=False).

    Returns {id: {"mean": float | None, "count": int}}. mean is None when
    count is 0 (no valid pixel fell inside the polygon) -- callers must
    never read that as a rainfall value of 0.0.
    """
    if len(geometries) != len(ids):
        raise ValueError(
            f"geometries ({len(geometries)}) and ids ({len(ids)}) must be the same length"
        )
    if len(ids) != len(set(ids)):
        raise ValueError("ids must be unique within one polygon_mean() call")

    stats = zonal_stats(
        list(geometries),
        str(raster_path),
        stats=["mean", "count"],
        all_touched=False,
        nodata=nodata,
    )

    return {
        unit_id: {"mean": stat["mean"], "count": stat["count"]}
        for unit_id, stat in zip(ids, stats)
    }