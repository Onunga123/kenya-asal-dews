"""Phase 1/2 immutability snapshot and comparison (acceptance T-44).

A snapshot records SHA-256 for every protected file and a content
fingerprint for every warehouse table, read through a read-only connection.
The warehouse file is fingerprinted by table content rather than file bytes
because DuckDB can rewrite file pages without any change to stored rows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

from src.phase3.common import (
    PROJECT_ROOT,
    config_hash,
    display_path,
    load_analysis_config,
    load_json,
    sha256_file,
    utc_now_iso,
    utc_stamp,
    write_json,
)

SNAPSHOT_VERSION = 1


def iter_protected_files(cfg: dict[str, Any], root: Path = PROJECT_ROOT) -> list[str]:
    prot = cfg["protection"]
    root = Path(root)
    exclude_prefixes = tuple(prot.get("exclude_prefixes", []))
    exclude_files = set(prot.get("exclude_files", []))
    found: set[str] = set()
    for rel_root in prot.get("file_roots", []):
        base = root / rel_root
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file():
                rel = path.relative_to(root).as_posix()
                if rel.startswith(exclude_prefixes) or rel in exclude_files:
                    continue
                found.add(rel)
    for rel in prot.get("extra_files", []):
        if (root / rel).is_file():
            found.add(rel)
    return sorted(found)


def warehouse_fingerprint(path: Path) -> dict[str, Any]:
    import duckdb

    if not Path(path).is_file():
        return {"error": f"warehouse not found: {path}"}
    con = duckdb.connect(str(path), read_only=True)
    try:
        tables = [r[0] for r in con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_type = 'BASE TABLE' ORDER BY table_name"
        ).fetchall()]
        out: dict[str, Any] = {}
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            columns = [[r[0], r[1]] for r in con.execute(f"DESCRIBE {quoted}").fetchall()]
            digest = hashlib.sha256()
            count = 0
            for row in con.execute(f"SELECT * FROM {quoted} ORDER BY ALL").fetchall():
                digest.update((json.dumps(list(row), default=str, ensure_ascii=False) + "\n").encode("utf-8"))
                count += 1
            out[table] = {"rows": count, "columns": columns, "content_sha256": digest.hexdigest()}
        return {"tables": out}
    finally:
        con.close()


def take_snapshot(cfg: dict[str, Any], root: Path = PROJECT_ROOT) -> dict[str, Any]:
    root = Path(root)
    files: dict[str, Any] = {}
    for rel in iter_protected_files(cfg, root):
        path = root / rel
        files[rel] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    missing = [rel for rel in cfg["protection"].get("extra_files", []) if not (root / rel).is_file()]
    try:
        warehouse = warehouse_fingerprint(root / cfg["paths"]["warehouse"])
    except Exception as exc:
        warehouse = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "snapshot_version": SNAPSHOT_VERSION,
        "created_at_utc": utc_now_iso(),
        "config_hash": config_hash(cfg["protection"]),
        "file_count": len(files),
        "total_bytes": sum(v["bytes"] for v in files.values()),
        "files": files,
        "missing_extra_files": missing,
        "warehouse": warehouse,
    }


def compare_snapshots(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    if baseline.get("config_hash") != current.get("config_hash"):
        issues.append({"type": "protection_rules_changed"})
    bf, cf = baseline.get("files", {}), current.get("files", {})
    for rel in sorted(bf.keys() - cf.keys()):
        issues.append({"type": "file_missing", "path": rel})
    for rel in sorted(cf.keys() - bf.keys()):
        issues.append({"type": "file_added", "path": rel})
    for rel in sorted(bf.keys() & cf.keys()):
        if bf[rel]["sha256"] != cf[rel]["sha256"]:
            issues.append({"type": "file_changed", "path": rel,
                           "baseline_sha256": bf[rel]["sha256"], "current_sha256": cf[rel]["sha256"]})
    bt = baseline.get("warehouse", {}).get("tables")
    ct = current.get("warehouse", {}).get("tables")
    if bt is None or ct is None:
        issues.append({"type": "warehouse_unreadable",
                       "baseline_error": baseline.get("warehouse", {}).get("error"),
                       "current_error": current.get("warehouse", {}).get("error")})
    else:
        for table in sorted(bt.keys() - ct.keys()):
            issues.append({"type": "table_missing", "table": table})
        for table in sorted(ct.keys() - bt.keys()):
            issues.append({"type": "table_added", "table": table})
        for table in sorted(bt.keys() & ct.keys()):
            b, c = bt[table], ct[table]
            if b["columns"] != c["columns"]:
                issues.append({"type": "table_schema_changed", "table": table})
            if b["rows"] != c["rows"] or b["content_sha256"] != c["content_sha256"]:
                issues.append({"type": "table_content_changed", "table": table,
                               "baseline_rows": b["rows"], "current_rows": c["rows"]})
    return {"status": "PASS" if not issues else "FAIL", "files_checked": len(bf),
            "tables_checked": len(bt or {}), "issues": issues}


def _snapshot_path(cfg: dict[str, Any], name: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError(f"Invalid snapshot name: {name!r}")
    return PROJECT_ROOT / cfg["paths"]["protection_dir"] / f"{name}.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 1/2 immutability snapshot and comparison.")
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("--name", default="phase2_baseline")
    snap.add_argument("--force", action="store_true", help="Overwrite an existing snapshot (not normally used)")
    comp = sub.add_parser("compare")
    comp.add_argument("--name", default="phase2_baseline")
    args = parser.parse_args(argv)

    cfg = load_analysis_config()
    path = _snapshot_path(cfg, args.name)

    if args.command == "snapshot":
        if path.exists() and not args.force:
            print(f"SNAPSHOT exists and was NOT overwritten: {display_path(path)}")
            return 0
        result = take_snapshot(cfg)
        write_json(path, result)
        tables = result["warehouse"].get("tables")
        print(f"SNAPSHOT written: {display_path(path)}")
        print(f"  files={result['file_count']} bytes={result['total_bytes']} "
              f"tables={len(tables) if tables is not None else 'UNREADABLE'} "
              f"missing_extra_files={result['missing_extra_files']}")
        if tables is None:
            print(f"  warehouse error: {result['warehouse'].get('error')}")
            return 1
        for name, info in sorted(tables.items()):
            print(f"    {name}: rows={info['rows']}")
        return 0

    if not path.exists():
        print(f"No baseline snapshot at {display_path(path)}")
        return 2
    result = compare_snapshots(load_json(path), take_snapshot(cfg))
    result.update({"baseline": display_path(path), "compared_at_utc": utc_now_iso()})
    report = path.parent / f"compare_{args.name}_{utc_stamp()}.json"
    write_json(report, result)
    print(f"IMMUTABILITY {result['status']}: files_checked={result['files_checked']} "
          f"tables_checked={result['tables_checked']} issues={len(result['issues'])}")
    for issue in result["issues"][:25]:
        print("  " + json.dumps(issue))
    print(f"  report: {display_path(report)}")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
