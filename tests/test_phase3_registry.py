"""Phase 3 registry tests (acceptance T-31; corrupted-fixture cases for T-37)."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb

from src.phase3.common import load_analysis_config, month_count
from src.phase3.registry import EXPECTED_ADMIN_IDS, verify_registry

SIX = [("KE-43", "Turkana"), ("KE-25", "Marsabit"), ("KE-24", "Mandera"),
       ("KE-46", "Wajir"), ("KE-07", "Garissa"), ("KE-09", "Isiolo")]


def _cfg() -> dict:
    return {"config_name": "phase3_analysis", "admin_level": "adm1",
            "counties": [{"admin_id": i, "county_name": n} for i, n in SIX],
            "paths": {"warehouse": "wh.duckdb", "boundaries_adm1": "adm1.geojson"}}


def _fixture(root: Path, *, rename: dict | None = None, corridor_extra: bool = False) -> None:
    con = duckdb.connect(str(root / "wh.duckdb"))
    con.execute("CREATE TABLE county (county_id VARCHAR PRIMARY KEY, adm1_name VARCHAR, adm1_pcode VARCHAR, "
                "centroid_lat DOUBLE, centroid_lon DOUBLE, is_corridor BOOLEAN)")
    rows = [(i, (rename or {}).get(i, n), i, 2.0, 38.0, True) for i, n in SIX]
    rows.append(("KE-30", "Nairobi", "KE-30", -1.3, 36.8, corridor_extra))
    con.executemany("INSERT INTO county VALUES (?, ?, ?, ?, ?, ?)", rows)
    con.close()
    features = [{"type": "Feature", "properties": {"shapeISO": i, "shapeName": n}, "geometry": None}
                for i, n in SIX + [("KE-30", "Nairobi")]]
    (root / "adm1.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8")


def _run(root: Path, cfg: dict, settings: list[str] | None = None) -> dict:
    return verify_registry(cfg, root=root, settings_counties=settings or [n for _, n in SIX])


def _status(result: dict, name: str) -> str:
    return next(c["status"] for c in result["checks"] if c["check"] == name)


def test_consistent_sources_pass(tmp_path):
    _fixture(tmp_path)
    result = _run(tmp_path, _cfg())
    assert result["status"] == "PASS", result["checks"]
    assert [r["admin_id"] for r in result["registry"]] == [i for i, _ in SIX]


def test_missing_county_fails(tmp_path):
    _fixture(tmp_path)
    cfg = _cfg()
    cfg["counties"] = cfg["counties"][:5]
    result = _run(tmp_path, cfg)
    assert result["status"] == "FAIL"
    assert _status(result, "config_exactly_six_counties") == "FAIL"
    assert _status(result, "config_matches_acceptance_set") == "FAIL"


def test_subcounty_style_identifier_fails(tmp_path):
    _fixture(tmp_path)
    cfg = _cfg()
    cfg["counties"][0]["admin_id"] = "KE-43-01"
    result = _run(tmp_path, cfg)
    assert _status(result, "config_matches_acceptance_set") == "FAIL"
    assert _status(result, "warehouse_county_ids_and_names") == "FAIL"


def test_warehouse_name_drift_fails(tmp_path):
    _fixture(tmp_path, rename={"KE-46": "Wajir North"})
    assert _status(_run(tmp_path, _cfg()), "warehouse_county_ids_and_names") == "FAIL"


def test_extra_corridor_county_fails(tmp_path):
    _fixture(tmp_path, corridor_extra=True)
    assert _status(_run(tmp_path, _cfg()), "warehouse_corridor_flags_match") == "FAIL"


def test_settings_drift_fails(tmp_path):
    _fixture(tmp_path)
    settings = [n for _, n in SIX[:5]] + ["Samburu"]
    assert _status(_run(tmp_path, _cfg(), settings), "settings_counties_match") == "FAIL"


def test_unreadable_warehouse_fails(tmp_path):
    _fixture(tmp_path)
    (tmp_path / "wh.duckdb").unlink()
    result = _run(tmp_path, _cfg())
    assert result["status"] == "FAIL"
    assert _status(result, "warehouse_county_table_readable") == "FAIL"


def test_real_config_declares_acceptance_contract():
    cfg = load_analysis_config()
    assert {c["admin_id"] for c in cfg["counties"]} == EXPECTED_ADMIN_IDS
    assert month_count(cfg["period"]["start"], cfg["period"]["end"]) == cfg["expected_months_per_county"] == 552
    assert cfg["expected_panel_rows"] == 552 * 6 == 3312
    assert (cfg["spi"]["calibration_start"], cfg["spi"]["calibration_end"]) == ("1981-01", "2020-12")
    assert cfg["spi"]["min_valid_per_fit"] == 20
    assert cfg["target"]["horizon_months"] == 1 and cfg["target"]["type"] == "binary"
