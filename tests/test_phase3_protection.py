"""Phase 1/2 immutability tests (acceptance T-44; corrupted-fixture cases for T-37)."""

from __future__ import annotations

import copy
from pathlib import Path

import duckdb

from src.phase3.common import load_analysis_config
from src.phase3.protection import compare_snapshots, take_snapshot

WAREHOUSE = "data/processed/warehouse.duckdb"


def _cfg() -> dict:
    return {"paths": {"warehouse": WAREHOUSE},
            "protection": {"file_roots": ["data", "docs/source"], "extra_files": ["keep.py"],
                           "exclude_prefixes": ["data/processed/phase3/", "data/features/phase3/"],
                           "exclude_files": [WAREHOUSE, WAREHOUSE + ".wal"]}}


def _build(root: Path) -> None:
    for folder in ("data/raw", "data/processed/phase3", "docs/source"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "data/raw/a.csv").write_text("x\n1\n", encoding="utf-8")
    (root / "docs/source/spec.txt").write_text("spec", encoding="utf-8")
    (root / "keep.py").write_text("print('keep')\n", encoding="utf-8")
    con = duckdb.connect(str(root / WAREHOUSE))
    con.execute("CREATE TABLE t (id INTEGER, v DOUBLE)")
    con.execute("INSERT INTO t VALUES (1, 1.5), (2, NULL)")
    con.close()


def _types(result: dict) -> set[str]:
    return {issue["type"] for issue in result["issues"]}


def test_repeat_snapshot_is_identical_and_excludes_warehouse_bytes(tmp_path):
    _build(tmp_path)
    first, second = take_snapshot(_cfg(), tmp_path), take_snapshot(_cfg(), tmp_path)
    assert compare_snapshots(first, second)["status"] == "PASS"
    assert set(first["files"]) == {"data/raw/a.csv", "docs/source/spec.txt", "keep.py"}
    assert first["warehouse"]["tables"]["t"]["rows"] == 2


def test_changed_file_fails(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    (tmp_path / "data/raw/a.csv").write_text("x\n2\n", encoding="utf-8")
    result = compare_snapshots(base, take_snapshot(_cfg(), tmp_path))
    assert result["status"] == "FAIL" and _types(result) == {"file_changed"}


def test_added_and_missing_files_fail(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    (tmp_path / "data/raw/new.csv").write_text("y", encoding="utf-8")
    (tmp_path / "docs/source/spec.txt").unlink()
    assert _types(compare_snapshots(base, take_snapshot(_cfg(), tmp_path))) == {"file_added", "file_missing"}


def test_phase3_derived_writes_are_allowed(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    (tmp_path / "data/processed/phase3/out.json").write_text("{}", encoding="utf-8")
    (tmp_path / "data/features/phase3").mkdir(parents=True)
    (tmp_path / "data/features/phase3/f.parquet").write_bytes(b"x")
    assert compare_snapshots(base, take_snapshot(_cfg(), tmp_path))["status"] == "PASS"


def test_warehouse_row_change_fails(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    con = duckdb.connect(str(tmp_path / WAREHOUSE))
    con.execute("UPDATE t SET v = 2.5 WHERE id = 1")
    con.close()
    assert _types(compare_snapshots(base, take_snapshot(_cfg(), tmp_path))) == {"table_content_changed"}


def test_warehouse_schema_change_fails(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    con = duckdb.connect(str(tmp_path / WAREHOUSE))
    con.execute("ALTER TABLE t ADD COLUMN w INTEGER")
    con.close()
    assert "table_schema_changed" in _types(compare_snapshots(base, take_snapshot(_cfg(), tmp_path)))


def test_unreadable_warehouse_fails(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    (tmp_path / WAREHOUSE).unlink()
    assert "warehouse_unreadable" in _types(compare_snapshots(base, take_snapshot(_cfg(), tmp_path)))


def test_changed_protection_rules_fail(tmp_path):
    _build(tmp_path)
    base = take_snapshot(_cfg(), tmp_path)
    loosened = copy.deepcopy(_cfg())
    loosened["protection"]["exclude_prefixes"].append("data/raw/")
    assert "protection_rules_changed" in _types(compare_snapshots(base, take_snapshot(loosened, tmp_path)))


def test_real_config_excludes_only_phase3_outputs():
    prot = load_analysis_config()["protection"]
    assert "data" in prot["file_roots"]
    assert all(p.startswith(("data/processed/phase3/", "data/features/phase3/")) for p in prot["exclude_prefixes"])
    assert set(prot["exclude_files"]) == {"data/processed/warehouse.duckdb", "data/processed/warehouse.duckdb.wal"}
