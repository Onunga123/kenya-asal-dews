"""Integrity audit and evidence extraction for acquired NDMA bulletins.

This is intentionally an evidence artifact, not a second rainfall-ingestion
path. Bulletin narrative is retained with page provenance; only structured
CSV/XLSX observations are loaded into ``rainfall_observation`` by ndma.py.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from config.settings import PROJECT_ROOT

ARCHIVE_URL = "https://knowledgeweb.ndma.go.ke/Public/Resources/CountyBulletins.aspx?ID=11"
COUNTY_YEAR_COUNTS = {
    ("Turkana", 2024): 9, ("Turkana", 2025): 10, ("Turkana", 2026): 8,
    ("Marsabit", 2024): 9, ("Marsabit", 2025): 10, ("Marsabit", 2026): 7,
    ("Wajir", 2024): 27, ("Wajir", 2025): 10, ("Wajir", 2026): 8,
    ("Mandera", 2024): 8, ("Mandera", 2025): 10, ("Mandera", 2026): 8,
    ("Garissa", 2024): 9, ("Garissa", 2025): 11, ("Garissa", 2026): 8,
    ("Isiolo", 2024): 10, ("Isiolo", 2025): 10, ("Isiolo", 2026): 8,
}
EXPECTED_REFERENCES = sum(COUNTY_YEAR_COUNTS.values())
KNOWN_404 = {("Turkana", 2024, "September")}
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "ndma" / "bulletins" / "ew_bulletins_20261213"
OUT_DIR = PROJECT_ROOT / "data" / "processed" / "ndma_bulletin_audit"
MANIFEST = RAW_DIR / "bulletin_manifest.csv"

_MONTHS = {m: i for i, m in enumerate(("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"), 1)}
_TOPICS = {
    "rainfall": re.compile(r"rainfall|precipitation|mm\b|long[- ]term average", re.I),
    "vegetation": re.compile(r"vegetation|NDVI|VCI|greenness", re.I),
    "drought_classification": re.compile(r"drought (?:phase|status|classification)|normal -|alert|alarm|emergency", re.I),
    "water": re.compile(r"water (?:availability|point|source)|borehole|pasture", re.I),
    "food_security_livelihood": re.compile(r"food security|livelihood|market|nutrition|coping", re.I),
}

_DATA_ROW_RE = re.compile(
    r'<tr id="ContentPlaceHolder1_docGrid_DXDataRow\d+".*?</tr>', re.I | re.S
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _local_records() -> list[dict[str, Any]]:
    if not MANIFEST.exists():
        return []
    with MANIFEST.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_archive_html(html_text: str) -> list[dict[str, Any]]:
    """Parse actual rendered DevExpress grid rows, without inventing records."""
    rows = []
    for block in _DATA_ROW_RE.findall(html_text):
        cells = re.findall(r'<td class="dxgv[^>]*>(.*?)</td>', block, re.I | re.S)
        link = re.search(
            r'href="ResourceDetails\.aspx\?doc=([0-9a-f-]{36})"[^>]*>(.*?)</a>',
            block, re.I | re.S,
        )
        if len(cells) < 4 or link is None:
            continue
        clean = lambda value: re.sub(
            r"\s+", " ", re.sub(r"<[^>]+>", "", value)
        ).strip()
        published = re.search(r'title="Published:\s*([^"]+)"', block, re.I)
        rows.append({
            "county": clean(cells[1]), "year": clean(cells[2]),
            "reporting_month": clean(cells[3]), "archive_document_id": link.group(1),
            "archive_title": clean(link.group(2)),
            "publication_date": published.group(1) if published else None,
            "archive_url": ARCHIVE_URL,
            "resolved_document_url": "https://knowledgeweb.ndma.go.ke/Public/Resources/ResourceDetails.aspx?doc=" + link.group(1),
            "evidence_status": "ARCHIVE_RENDERED_GRID",
        })
    return rows


def review_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Classify extracted snippets conservatively; no numeric acceptance."""
    reviewed = []
    for row in evidence:
        text = row.get("original_value_text", "")
        has_number = bool(re.search(r"\d+(?:\.\d+)?", text))
        result = dict(row)
        result["review_classification"] = (
            "NUMERICAL_CANDIDATE_REQUIRES_VALIDATION" if has_number
            else "QUALITATIVE_EVIDENCE_REQUIRES_VALIDATION"
        )
        result["accepted_into_warehouse"] = False
        result["review_status"] = "REVIEW_REQUIRED"
        result["review_notes"] = (
            "Candidate only; page context and unit/geography/period require human validation."
            if has_number else
            "Qualitative context retained; not a structured observation."
        )
        reviewed.append(result)
    return reviewed


def audit_documents() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return integrity records and page/topic evidence for local PDFs."""
    records, evidence = [], []
    for item in _local_records():
        path = Path(item["local_path"])
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        exists = path.exists()
        raw = path.read_bytes() if exists else b""
        sha = _sha256(path) if exists else None
        signature = raw[:5].decode("latin1") if exists else None
        extraction_status, pages, error = "FAILED", 0, None
        if exists and signature == "%PDF-":
            try:
                reader = PdfReader(str(path))
                pages = len(reader.pages)
                extraction_status = "EXTRACTED"
                for page_number, page in enumerate(reader.pages, 1):
                    text = (page.extract_text() or "").strip()
                    if not text:
                        continue
                    for field, pattern in _TOPICS.items():
                        match = pattern.search(text)
                        if match:
                            start = max(0, match.start() - 160)
                            end = min(len(text), match.end() + 280)
                            evidence.append({
                                "source_file": str(path), "sha256": sha,
                                "county": item["county"], "year": int(item["year"]),
                                "reporting_month": item["observation_month"],
                                "page": page_number, "extracted_field": field,
                                "original_value_text": text[start:end].replace("\n", " "),
                                "normalized_value": None, "unit": None,
                                "extraction_method": "pypdf text extraction; topic-context evidence",
                                "validation_status": "REVIEW_REQUIRED",
                                "notes": "Narrative context; not independently verified and not loaded as a numeric observation.",
                            })
            except Exception as exc:  # preserve failure as evidence
                error = f"{type(exc).__name__}: {exc}"
        records.append({
            "record_type": "acquired_bulletin", "disposition": "DOWNLOADED_VERIFIED" if extraction_status == "EXTRACTED" and sha == item["sha256"] else "UNRESOLVED",
            "county": item["county"], "year": item["year"], "reporting_month": item["observation_month"],
            "archive_title": item["original_filename"], "archive_document_id": None,
            "archive_url": item["source_url"], "resolved_document_url": None,
            "local_path": str(path), "byte_count": path.stat().st_size if exists else None,
            "sha256": sha, "manifest_sha256": item["sha256"], "pdf_signature": signature,
            "signature_valid": signature == "%PDF-", "extraction_status": extraction_status,
            "page_count": pages, "retrieval_outcome": "SUPPLIED_ARCHIVE" if exists else "MISSING_LOCAL_FILE",
            "reconciliation_notes": "Supplied/local manifest record; archive GUID not present in surviving evidence.",
            "error": error,
        })
    return records, evidence


def build_reconciliation(acquired: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Expand the surviving aggregate inventory into an honest audit ledger.

    The historical inventory does not contain 180 row-level GUIDs. Consequently
    unobserved slots remain UNRESOLVED rather than being falsely called 404.
    """
    by_period = {(r["county"], int(r["year"]), r["reporting_month"]): r for r in acquired}
    rows = []
    for (county, year), count in COUNTY_YEAR_COUNTS.items():
        used = set()
        for ordinal in range(1, count + 1):
            match = next((k for k in by_period if k[0] == county and k[1] == year and k not in used), None)
            if match:
                used.add(match); source = by_period[match]
                rows.append({"record_type": "archive_inventory_slot", "archive_reference_key": f"{county}:{year}:{ordinal:02d}", **source, "evidence_scope": "local_manifest"})
            else:
                month = next(
                    (m for m in _MONTHS if (county, year, m) in KNOWN_404 and (county, year, m) not in used),
                    None,
                )
                if month:
                    used.add((county, year, month))
                    rows.append({"record_type": "archive_inventory_slot", "archive_reference_key": f"{county}:{year}:{ordinal:02d}", "disposition": "CONFIRMED_404", "county": county, "year": year, "reporting_month": month, "archive_title": f"{county} DEW Bulletin {month} {year}", "evidence_scope": "prior HTTP 404 evidence"})
                else:
                    rows.append({"record_type": "archive_inventory_slot", "archive_reference_key": f"{county}:{year}:{ordinal:02d}", "disposition": "UNRESOLVED", "county": county, "year": year, "reporting_month": None, "archive_title": None, "evidence_scope": "aggregate inventory only; row-level GUID/title unavailable"})
    return rows


def run() -> dict[str, Any]:
    acquired, evidence = audit_documents()
    reconciliation = build_reconciliation(acquired)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    retrieved = datetime.now(timezone.utc).isoformat()
    for row in acquired + reconciliation:
        row["audit_timestamp_utc"] = retrieved
    with (OUT_DIR / "bulletin_reconciliation.jsonl").open("w", encoding="utf-8") as handle:
        for row in reconciliation: handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (OUT_DIR / "bulletin_evidence.jsonl").open("w", encoding="utf-8") as handle:
        for row in review_evidence(evidence): handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    archive_html = OUT_DIR / "archive_response.html"
    actual_inventory = parse_archive_html(archive_html.read_text(encoding="utf-8", errors="replace")) if archive_html.exists() else []
    with (OUT_DIR / "archive_inventory_actual.jsonl").open("w", encoding="utf-8") as handle:
        for row in actual_inventory:
            row["audit_timestamp_utc"] = retrieved
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (OUT_DIR / "content_review_summary.json").open("w", encoding="utf-8") as handle:
        json.dump({
            "total": len(evidence), "accepted_qualitative": 0,
            "accepted_numerical": 0, "review_required": len(evidence),
            "warehouse_integration": "NONE; page-level narrative is not safely representable by the approved schema",
        }, handle, ensure_ascii=False, indent=2)
    with (OUT_DIR / "acquired_document_integrity.json").open("w", encoding="utf-8") as handle:
        json.dump(acquired, handle, ensure_ascii=False, indent=2)
    dispositions = {}
    for row in reconciliation: dispositions[row["disposition"]] = dispositions.get(row["disposition"], 0) + 1
    return {"inventory_references": len(reconciliation), "actual_archive_records_in_saved_response": len(actual_inventory), "acquired_verified": len(acquired), "evidence_records": len(evidence), "dispositions": dispositions, "output_dir": str(OUT_DIR), "limitation": "Saved archive response is a rendered current-page view (not a complete six-county historical export); aggregate legacy slots remain unresolved."}