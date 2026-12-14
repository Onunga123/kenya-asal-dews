from pathlib import Path

from src.ingestion import ndma_bulletin_audit as audit


def test_reconciliation_preserves_180_slots_without_inventing_404s():
    acquired = [{
        "county": "Marsabit", "year": 2026, "reporting_month": "January",
        "disposition": "DOWNLOADED_VERIFIED",
    }]
    rows = audit.build_reconciliation(acquired)
    assert len(rows) == audit.EXPECTED_REFERENCES == 180
    assert sum(row["disposition"] == "CONFIRMED_404" for row in rows) == 1
    assert sum(row["disposition"] == "DOWNLOADED_VERIFIED" for row in rows) == 1
    assert sum(row["disposition"] == "UNRESOLVED" for row in rows) == 178


def test_local_bulletins_have_integrity_and_page_provenance():
    records, evidence = audit.audit_documents()
    assert len(records) == 9
    assert all(row["disposition"] == "DOWNLOADED_VERIFIED" for row in records)
    assert all(row["signature_valid"] and row["sha256"] == row["manifest_sha256"] for row in records)
    assert all(row["extraction_status"] == "EXTRACTED" and row["page_count"] > 0 for row in records)
    assert evidence
    assert all(row["page"] >= 1 and row["sha256"] for row in evidence)


def test_audit_outputs_materialize_honest_reconciliation():
    result = audit.run()
    assert result["inventory_references"] == 180
    assert result["acquired_verified"] == 9
    assert result["dispositions"] == {
        "CONFIRMED_404": 1, "UNRESOLVED": 170, "DOWNLOADED_VERIFIED": 9,
    }
    for filename in (
        "bulletin_reconciliation.jsonl",
        "bulletin_evidence.jsonl",
        "acquired_document_integrity.json",
    ):
        assert (Path(result["output_dir"]) / filename).exists()


def test_parse_archive_html_requires_actual_guid_and_returns_rendered_rows():
    html = '''
    <tr id="ContentPlaceHolder1_docGrid_DXDataRow0">
      <td class="dxgvCommandColumn_Material dxgv"></td>
      <td class="dxgv dx-ellipsis">Isiolo</td><td class="dxgv dx-ellipsis">2026</td>
      <td class="dxgv dx-ellipsis">October</td>
      <td><a href="ResourceDetails.aspx?doc=3e9498fd-00c4-48cf-bba9-594e00b677bf">
      Isiolo County Drought Early Warning Bulletin October 2026</a>
      <span title="Published: 2026-11-20"></span></td>
    </tr>'''
    rows = audit.parse_archive_html(html)
    assert len(rows) == 1
    assert rows[0]["archive_document_id"] == "3e9498fd-00c4-48cf-bba9-594e00b677bf"
    assert rows[0]["county"] == "Isiolo"
    assert rows[0]["reporting_month"] == "October"
    assert rows[0]["evidence_status"] == "ARCHIVE_RENDERED_GRID"


def test_content_review_never_accepts_numeric_or_qualitative_text():
    reviewed = audit.review_evidence([{
        "original_value_text": "Rainfall was 12 mm.", "source_file": "x.pdf", "page": 3,
    }, {
        "original_value_text": "Water access remained difficult.", "source_file": "x.pdf", "page": 4,
    }])
    assert {row["review_classification"] for row in reviewed} == {
        "NUMERICAL_CANDIDATE_REQUIRES_VALIDATION",
        "QUALITATIVE_EVIDENCE_REQUIRES_VALIDATION",
    }
    assert all(row["accepted_into_warehouse"] is False for row in reviewed)