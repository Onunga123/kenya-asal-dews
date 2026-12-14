import math

import pandas as pd
import pytest

from src.ingestion import era5_stub, vulnerability
from src.source_status import SourceStatus, redacted_summary


def test_source_states_and_era5_stub_do_not_create_observations():
    result = era5_stub.run()
    assert result["status"]["state"] == "STUB"
    assert result["rows_written"] == 0
    assert result["observations"] == []
    assert era5_stub.contract()["units"]["2m_temperature"] == "K"


def test_vulnerability_catalog_is_metadata_only():
    catalog = vulnerability.catalog()
    assert set(catalog["sources"]) == {"WorldPop", "WPdx"}
    assert catalog["status"]["state"] == "PENDING"


def test_vulnerability_validation_rejects_unmatched_duplicate_and_nonfinite():
    frame = pd.DataFrame([{"admin_id": "Turkana", "reference_year": 2020, "value": 1.0}])
    assert vulnerability.validate_frame(frame, source_name="WorldPop")["rows"] == 1
    with pytest.raises(ValueError):
        vulnerability.validate_frame(pd.concat([frame, frame]), source_name="WorldPop")
    with pytest.raises(ValueError):
        vulnerability.validate_frame(frame.assign(admin_id="Not a corridor county"), source_name="WPdx")
    with pytest.raises(ValueError):
        vulnerability.validate_frame(frame.assign(value=math.inf), source_name="WorldPop")


def test_status_summary_contains_no_secret_like_fields():
    summary = redacted_summary([SourceStatus("x", "CACHE", "2024", "local cache")])
    assert summary["state_counts"] == {"CACHE": 1}