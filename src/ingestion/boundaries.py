"""Fetch geoBoundaries KEN ADM1/ADM2, save raw GeoJSON, build county/sub_county.

Handoff spec (~line 432, Table 18 Order 4): fetch geoBoundaries KEN ADM1 and
ADM2 (gbOpen current) via the API record; save GeoJSON to
data/raw/geometry/; build county and sub_county tables with stable ids,
names, pcodes, centroids; flag the six corridor counties. Test target:
290 ADM2 nationally; six ADM1 present; plot sanity file in outputs/figures/.

API shape, verified against geoBoundaries own documentation
(https://wmgeolab.github.io/gbWeb/api.html) rather than assumed from memory:
GET https://www.geoboundaries.org/api/current/gbOpen/{ISO3}/{ADM}/ returns a
JSON object whose "gjDownloadURL" field is the GeoJSON download link.
Each GeoJSON feature's properties carry shapeName, shapeISO, shapeID,
shapeGroup, shapeType (confirmed against geoBoundaries published table
schema, e.g. the project's Earth Engine catalog entries).

Two technical decisions made here (not dictated verbatim by the Handoff,
disclosed rather than silently assumed):

1. Stable ids (Handoff's own wording): shapeISO (an ISO 3166-2 admin code,
   e.g. "KE-30") is used as county_id/subcounty_id whenever geoBoundaries
   provides one -- it is human-meaningful and stable across geoBoundaries
   releases. Kenya's ADM2 (sub-county) level has no official ISO 3166-2
   code, so sub-counties fall back to geoBoundaries own shapeID, which is
   stable within the "current" release used here.
2. geoBoundaries ADM2 features carry no parent-ADM1 reference field at
   all (confirmed against the documented table schema above) -- so a
   sub-county's county_id is resolved with a spatial join: each ADM2
   polygon's representative point (guaranteed inside the polygon, unlike a
   centroid) tested for containment within an ADM1 polygon. A sub-county
   whose representative point does not fall within any ADM1 polygon (a
   boundary-precision edge case) is logged as a warning and excluded from
   the upsert batch rather than written with a guessed or null county_id,
   since county_id is NOT NULL in the schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import geopandas as gpd

from config.logging_config import get_logger
from config.settings import PROJECT_ROOT
from src import db
from src.ingestion import utils

logger = get_logger(__name__)

GEOBOUNDARIES_API = "https://www.geoboundaries.org/api/current/gbOpen/KEN/{adm}/"
RAW_GEOMETRY_DIR = PROJECT_ROOT / "data" / "raw" / "geometry"
SANITY_PLOT_PATH = PROJECT_ROOT / "outputs" / "figures" / "boundaries_sanity.png"

# The six Handoff corridor counties, matched against geoBoundaries shapeName.
CORRIDOR_COUNTIES = {"Turkana", "Marsabit", "Wajir", "Mandera", "Garissa", "Isiolo"}

# Africa Albers Equal Area Conic: used only for area/centroid arithmetic in
# metres, never for anything stored or displayed in degrees.
EQUAL_AREA_CRS = "ESRI:102022"


def _shape_id(props: Mapping[str, Any]) -> str:
    """Prefer geoBoundaries ISO admin code; fall back to its shapeID."""
    iso = (props.get("shapeISO") or "").strip()
    if iso:
        return iso
    return str(props["shapeID"])


def _fetch_boundary(adm: str, session=None, conn=None) -> Path:
    """Resolve gjDownloadURL for KEN/{adm} via the API record, download the
    GeoJSON to data/raw/geometry/, and log its provenance. Returns the path.
    """
    session = session or utils.get_session()
    api_url = GEOBOUNDARIES_API.format(adm=adm)
    record = utils.fetch(api_url, session=session).json()
    gj_url = record["gjDownloadURL"]

    dest = RAW_GEOMETRY_DIR / f"geoBoundaries-KEN-{adm}.geojson"
    result = utils.download_file(gj_url, dest, session=session)

    gdf = gpd.read_file(dest)
    utils.log_provenance(
        dataset_name=f"geoBoundaries_KEN_{adm}",
        organisation="geoBoundaries (wmgeolab)",
        access_url=gj_url,
        license=record.get("boundaryLicense", "") or "",
        sha256=result["sha256"],
        row_count=len(gdf),
        open_status="open",
        conn=conn,
    )
    return dest


def build_county_rows(adm1: gpd.GeoDataFrame) -> list[dict[str, Any]]:
    """One row per ADM1 feature: stable id, name, pcode, centroid, corridor flag."""
    adm1_proj = adm1.to_crs(EQUAL_AREA_CRS)
    centroids_wgs84 = gpd.GeoSeries(
        adm1_proj.geometry.centroid, crs=EQUAL_AREA_CRS
    ).to_crs(4326)

    rows = []
    for (_, feature), centroid in zip(adm1.iterrows(), centroids_wgs84):
        name = str(feature["shapeName"]).strip()
        rows.append(
            {
                "county_id": _shape_id(feature),
                "adm1_name": name,
                "adm1_pcode": (feature.get("shapeISO") or "").strip() or None,
                "centroid_lat": float(centroid.y),
                "centroid_lon": float(centroid.x),
                "is_corridor": name in CORRIDOR_COUNTIES,
            }
        )
    return rows


def assign_parent_county(
    adm2: gpd.GeoDataFrame, adm1: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    """Return adm2 with a 'county_id' column resolved by spatial join: each
    ADM2 polygon's representative point tested for containment within an
    ADM1 polygon. Rows that match no ADM1 polygon are dropped and logged.
    """
    rep_points = adm2.geometry.representative_point()
    rep_gdf = gpd.GeoDataFrame(
        {"_adm2_idx": adm2.index}, geometry=rep_points, crs=adm2.crs
    )
    adm1_lookup = adm1[["shapeISO", "shapeID", "geometry"]].copy()

    joined = gpd.sjoin(rep_gdf, adm1_lookup, how="left", predicate="within")
    joined = joined.drop_duplicates(subset="_adm2_idx")  # a point on a shared edge

    unmatched = joined[joined["shapeID"].isna()]
    if len(unmatched) > 0:
        names = adm2.loc[unmatched["_adm2_idx"], "shapeName"].tolist()
        logger.warning(
            "assign_parent_county: %d ADM2 feature(s) matched no ADM1 polygon "
            "and will be excluded: %s",
            len(unmatched), names,
        )

    matched = joined.dropna(subset=["shapeID"]).copy()
    matched["county_id"] = [
        _shape_id({"shapeISO": iso, "shapeID": sid})
        for iso, sid in zip(matched["shapeISO"], matched["shapeID"])
    ]

    result = adm2.loc[matched["_adm2_idx"]].copy()
    result["county_id"] = matched["county_id"].values
    return result


def build_subcounty_rows(adm2_with_parent: gpd.GeoDataFrame) -> list[dict[str, Any]]:
    """One row per matched ADM2 feature: stable id, parent county_id, name,
    pcode, area in km^2 (computed in an equal-area projection).
    """
    proj = adm2_with_parent.to_crs(EQUAL_AREA_CRS)
    areas_km2 = proj.geometry.area / 1_000_000.0

    rows = []
    for (_, feature), area in zip(adm2_with_parent.iterrows(), areas_km2):
        rows.append(
            {
                "subcounty_id": _shape_id(feature),
                "county_id": feature["county_id"],
                "adm2_name": str(feature["shapeName"]).strip(),
                "adm2_pcode": (feature.get("shapeISO") or "").strip() or None,
                "area_km2": float(area),
            }
        )
    return rows


def save_sanity_plot(
    adm1: gpd.GeoDataFrame, adm2: gpd.GeoDataFrame, path: Path | None = None
) -> Path:
    """Plot ADM2 boundaries under ADM1 boundaries (corridor counties
    highlighted) and save as a PNG, for visual sanity-checking the fetch.

    path defaults to the module-level SANITY_PLOT_PATH, resolved at call
    time (not at import time) so tests can monkeypatch it.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    if path is None:
        path = SANITY_PLOT_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 8))
    adm2.boundary.plot(ax=ax, linewidth=0.3, color="grey")
    adm1.boundary.plot(ax=ax, linewidth=1.0, color="black")
    corridor_mask = adm1["shapeName"].str.strip().isin(CORRIDOR_COUNTIES)
    if corridor_mask.any():
        adm1[corridor_mask].plot(ax=ax, color="tab:orange", alpha=0.3)
    ax.set_title(f"Kenya ADM1 (n={len(adm1)}) / ADM2 (n={len(adm2)}) -- corridor highlighted")
    ax.set_axis_off()
    fig.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return path


def run(conn=None) -> dict[str, int]:
    """Fetch ADM1+ADM2, build and upsert county/sub_county, save a sanity
    plot. Returns counts for the caller to check against acceptance targets.
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)

    session = utils.get_session()
    adm1_path = _fetch_boundary("ADM1", session=session, conn=conn)
    adm2_path = _fetch_boundary("ADM2", session=session, conn=conn)

    adm1 = gpd.read_file(adm1_path)
    adm2 = gpd.read_file(adm2_path)

    county_rows = build_county_rows(adm1)
    db.upsert_rows("county", county_rows, conn=conn)

    adm2_with_parent = assign_parent_county(adm2, adm1)
    subcounty_rows = build_subcounty_rows(adm2_with_parent)
    db.upsert_rows("sub_county", subcounty_rows, conn=conn)

    save_sanity_plot(adm1, adm2)

    return {
        "adm1_count": len(adm1),
        "adm2_count": len(adm2),
        "adm2_matched": len(adm2_with_parent),
        "corridor_count": sum(r["is_corridor"] for r in county_rows),
        "county_rows_written": len(county_rows),
        "sub_county_rows_written": len(subcounty_rows),
    }