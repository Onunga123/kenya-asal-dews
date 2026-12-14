"""Verified six-county registry for Phase 3 (acceptance T-31).

The registry is declared once in config/phase3_analysis.json and verified
read-only against existing Phase 1/2 sources: config.settings.COUNTIES, the
geoBoundaries ADM1 file and the warehouse county table. No identifier is
invented here; every admin_id must already exist in those sources.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable

from src.phase3.common import (
    PROJECT_ROOT,
    config_hash,
    display_path,
    load_analysis_config,
    load_json,
    utc_now_iso,
    write_json,
)

EXPECTED_ADMIN_IDS = frozenset({"KE-43", "KE-25", "KE-24", "KE-46", "KE-07", "KE-09"})


def _norm(value: Any) -> str:
    return " ".join(str(value).replace("-", " ").split()).casefold()


def verify_registry(
    cfg: dict[str, Any] | None = None,
    *,
    root: Path = PROJECT_ROOT,
    warehouse_path: Path | None = None,
    boundaries_path: Path | None = None,
    settings_counties: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Return a PASS/FAIL report; never writes to any source."""
    cfg = cfg if cfg is not None else load_analysis_config()
    root = Path(root)
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: Any) -> None:
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    counties = list(cfg.get("counties", []))
    ids = [str(c.get("admin_id")) for c in counties]
    names = [str(c.get("county_name")) for c in counties]
    name_by_id = dict(zip(ids, names))

    add("config_exactly_six_counties", len(counties) == 6, {"count": len(counties)})
    add("config_unique_admin_ids", len(set(ids)) == len(ids), {"admin_ids": ids})
    add("config_unique_county_names", len({_norm(n) for n in names}) == len(names), {"county_names": names})
    add("config_matches_acceptance_set", set(ids) == EXPECTED_ADMIN_IDS,
        {"missing": sorted(EXPECTED_ADMIN_IDS - set(ids)), "unexpected": sorted(set(ids) - EXPECTED_ADMIN_IDS)})
    add("config_admin_level_adm1", cfg.get("admin_level") == "adm1", {"admin_level": cfg.get("admin_level")})

    if settings_counties is None:
        from config.settings import COUNTIES as settings_counties  # read-only Phase 1 setting
    settings_list = [str(n) for n in settings_counties]
    add("settings_counties_match", {_norm(n) for n in settings_list} == {_norm(n) for n in names},
        {"settings": sorted(settings_list), "config": sorted(names)})

    bpath = Path(boundaries_path) if boundaries_path else root / cfg["paths"]["boundaries_adm1"]
    if bpath.is_file():
        geo = load_json(bpath)
        iso: dict[Any, Any] = {}
        for feature in geo.get("features", []):
            props = feature.get("properties") or {}
            iso[props.get("shapeISO")] = props.get("shapeName")
        mismatches = {i: iso.get(i) for i in ids if i not in iso or _norm(iso[i]) != _norm(name_by_id[i])}
        add("boundaries_adm1_ids_and_names", not mismatches, {"features": len(iso), "mismatches": mismatches})
    else:
        add("boundaries_adm1_ids_and_names", False, {"error": f"not found: {bpath}"})

    wpath = Path(warehouse_path) if warehouse_path else root / cfg["paths"]["warehouse"]
    warehouse_rows: dict[str, tuple] = {}
    try:
        import duckdb

        con = duckdb.connect(str(wpath), read_only=True)
        try:
            rows = con.execute(
                "SELECT county_id, adm1_name, adm1_pcode, centroid_lat, centroid_lon, is_corridor "
                "FROM county ORDER BY county_id"
            ).fetchall()
        finally:
            con.close()
        warehouse_rows = {r[0]: r for r in rows}
        drift = {i: (warehouse_rows[i][1] if i in warehouse_rows else None) for i in ids
                 if i not in warehouse_rows or _norm(warehouse_rows[i][1]) != _norm(name_by_id[i])}
        add("warehouse_county_ids_and_names", not drift, {"county_rows": len(rows), "mismatches": drift})
        bad_pcode = {i: warehouse_rows[i][2] for i in ids if i in warehouse_rows and warehouse_rows[i][2] != i}
        add("warehouse_pcode_equals_admin_id", not bad_pcode, {"mismatches": bad_pcode})
        corridor = sorted(r[0] for r in rows if r[5])
        add("warehouse_corridor_flags_match", set(corridor) == set(ids), {"corridor_ids": corridor})
    except Exception as exc:  # reported, never swallowed
        add("warehouse_county_table_readable", False, {"error": f"{type(exc).__name__}: {exc}"})

    registry = []
    for order, (admin_id, name) in enumerate(zip(ids, names), start=1):
        w = warehouse_rows.get(admin_id)
        registry.append({
            "registry_order": order, "admin_id": admin_id, "county_name": name,
            "admin_level": cfg.get("admin_level"),
            "centroid_lat": w[3] if w else None, "centroid_lon": w[4] if w else None,
        })

    status = "PASS" if all(c["status"] == "PASS" for c in checks) else "FAIL"
    return {"status": status, "verified_at_utc": utc_now_iso(), "config_hash": config_hash(cfg),
            "checks": checks, "registry": registry}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the Phase 3 six-county registry (read-only).")
    parser.add_argument("--report", default=None, help="Optional report path")
    args = parser.parse_args(argv)
    cfg = load_analysis_config()
    result = verify_registry(cfg)
    report = Path(args.report) if args.report else PROJECT_ROOT / cfg["paths"]["derived_root"] / "reports" / "registry_verification.json"
    write_json(report, result)
    for check in result["checks"]:
        print(f"  [{check['status']}] {check['check']}: {json.dumps(check['detail'], default=str)[:300]}")
    print(f"REGISTRY {result['status']} -> {display_path(report)}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
