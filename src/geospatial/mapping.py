"""IPC area <-> county mapping (Handoff Table 5 / Section 6 Step 5).

Loads/extends config/admin_mapping.csv: ipc_area_title, ipc_area_id, anl_id,
county_id, adm1_pcode, match_method, mapped_at. Matches each IPC area to one
of the six corridor counties by exact (normalised) title first, falling back
to centroid-in-polygon against the cached ADM1 geometry (boundaries.py).
Never guesses: an area matching neither method is written to the unmatched
report and excluded from the mapping (and so from downstream ipc_observation
ingestion) until a human extends config/admin_mapping.csv by hand -- an
existing row with a non-empty county_id for a given ipc_area_id is always
respected as-is and never re-derived or overwritten.

A real live pull (13 Dec 2026) showed that IPC's Kenya analyses list some
areas as distinct sub-divisions inside a corridor county (Dadaab inside
Garissa; Kakuma and Kalobeyei inside Turkana) rather than only the county
itself. These titles never match our six county names, but a centroid
fallback could still wrongly resolve them to a corridor county alongside
its own title-matched entry, producing two rows for one county-period.
match_areas() therefore flags -- but does not silently drop -- a run where
more than one distinct area title resolves to the same county_id, so a
human reviewing config/admin_mapping.csv can decide whether to exclude the
sub-area rows (by blanking their county_id in the CSV).
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd

from config.logging_config import get_logger
from config.settings import ADMIN_MAPPING_PATH
from src.ingestion import boundaries

logger = get_logger(__name__)

MAPPING_COLUMNS = [
    "ipc_area_title", "ipc_area_id", "anl_id", "county_id",
    "adm1_pcode", "match_method", "mapped_at",
]


def _normalise_title(title: str) -> str:
    t = str(title).strip().lower()
    if t.endswith(" county"):
        t = t[: -len(" county")]
    return t.strip()


def _corridor_name_lookup_and_geoms() -> tuple[dict[str, tuple[str, str]], list[tuple[str, str, Any]]]:
    """{normalised county name: (county_id, adm1_pcode)}, and [(county_id, adm1_pcode, geometry)]
    for the six corridor counties, from boundaries.py's cached ADM1 GeoJSON (the
    same file chirps.py reuses). Raises if that cache is missing or incomplete.
    """
    adm1_path = boundaries.RAW_GEOMETRY_DIR / "geoBoundaries-KEN-ADM1.geojson"
    if not adm1_path.exists():
        raise FileNotFoundError(
            f"{adm1_path} not found -- run src.ingestion.boundaries.run() first "
            "(Phase 2A Step 4) so the ADM1 geometry cache exists."
        )
    adm1 = gpd.read_file(adm1_path)

    name_lookup: dict[str, tuple[str, str]] = {}
    geoms: list[tuple[str, str, Any]] = []
    found_names: set[str] = set()
    for _, feature in adm1.iterrows():
        name = str(feature["shapeName"]).strip()
        if name not in boundaries.CORRIDOR_COUNTIES:
            continue
        county_id = boundaries._shape_id(feature)
        pcode = str(feature.get("shapeISO") or county_id)
        name_lookup[_normalise_title(name)] = (county_id, pcode)
        geoms.append((county_id, pcode, feature.geometry))
        found_names.add(name)

    missing = boundaries.CORRIDOR_COUNTIES - found_names
    if missing:
        raise ValueError(
            f"Corridor counties missing from the cached ADM1 geometry: {sorted(missing)}"
        )
    return name_lookup, geoms


def _load_existing(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {row["ipc_area_id"]: row for row in csv.DictReader(f)}


def _write_mapping(rows_by_id: dict[str, dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=MAPPING_COLUMNS)
        writer.writeheader()
        for row in rows_by_id.values():
            writer.writerow({col: row.get(col, "") for col in MAPPING_COLUMNS})


def match_areas(
    areas: list[dict[str, Any]],
    mapping_path: Path | None = None,
) -> dict[str, Any]:
    """Match each area to a corridor county. areas: list of dicts with keys
    "ipc_area_title", "ipc_area_id", "anl_id" (optional), "geometry" (a
    shapely geometry, Point or Polygon/MultiPolygon, or None).

    Returns {"mapping": {ipc_area_id: county_id}, "unmatched": [area, ...],
    "conflicts": {county_id: [distinct titles mapped to it]}} (conflicts
    only includes county_ids with more than one distinct title this run).
    Extends config/admin_mapping.csv in place; never overwrites an existing
    row that already carries a non-empty county_id for that ipc_area_id.
    """
    mapping_path = mapping_path or ADMIN_MAPPING_PATH
    name_lookup, geoms = _corridor_name_lookup_and_geoms()
    existing = _load_existing(mapping_path)

    rows_by_id: dict[str, dict[str, str]] = dict(existing)
    mapping: dict[str, str] = {}
    unmatched: list[dict[str, Any]] = []
    resolved_to_county: dict[str, set[str]] = {}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    for area in areas:
        ipc_area_id = str(area["ipc_area_id"])
        title = area["ipc_area_title"]

        existing_row = existing.get(ipc_area_id)
        if existing_row and existing_row.get("county_id"):
            county_id = existing_row["county_id"]
            mapping[ipc_area_id] = county_id
            resolved_to_county.setdefault(county_id, set()).add(title)
            continue

        title_key = _normalise_title(title)
        county_id = pcode = method = None
        if title_key in name_lookup:
            county_id, pcode = name_lookup[title_key]
            method = "title"
        else:
            geom = area.get("geometry")
            if geom is not None:
                point = geom if geom.geom_type == "Point" else geom.centroid
                hits = [(cid, pc) for cid, pc, g in geoms if g.contains(point)]
                if len(hits) == 1:
                    county_id, pcode = hits[0]
                    method = "centroid"

        if county_id is None:
            unmatched.append(area)
            rows_by_id[ipc_area_id] = {
                "ipc_area_title": title, "ipc_area_id": ipc_area_id,
                "anl_id": str(area.get("anl_id", "")), "county_id": "",
                "adm1_pcode": "", "match_method": "", "mapped_at": now,
            }
            continue

        mapping[ipc_area_id] = county_id
        resolved_to_county.setdefault(county_id, set()).add(title)
        rows_by_id[ipc_area_id] = {
            "ipc_area_title": title, "ipc_area_id": ipc_area_id,
            "anl_id": str(area.get("anl_id", "")), "county_id": county_id,
            "adm1_pcode": pcode or "", "match_method": method, "mapped_at": now,
        }

    _write_mapping(rows_by_id, mapping_path)

    conflicts = {cid: sorted(titles) for cid, titles in resolved_to_county.items() if len(titles) > 1}
    if conflicts:
        logger.warning("IPC area mapping conflicts (same county from multiple area titles): %s", conflicts)

    return {"mapping": mapping, "unmatched": unmatched, "conflicts": conflicts}


def build_mapping(areas: list[dict[str, Any]], mapping_path: Path | None = None) -> dict[str, Any]:
    """Alias kept for the Handoff's named function (build_mapping(), match_areas());
    match_areas() already both matches and persists the mapping file.
    """
    return match_areas(areas, mapping_path=mapping_path)