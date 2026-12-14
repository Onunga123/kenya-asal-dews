import pandas as pd
import pytest

from src import db
from src.ingestion import synthetic_rainfall as synthetic


def test_generation_is_complete_deterministic_and_explicitly_synthetic():
    first = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    second = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    assert first.equals(second)
    assert len(first) == 6 * 27 * 12
    assert first.groupby("county_id").size().eq(324).all()
    assert first.duplicated(["county_id", "year", "month"]).sum() == 0
    assert first["unit"].eq("mm/month").all()
    assert first["source_status"].eq("SYNTHETIC").all()
    assert not first["official_observation"].any()
    assert first["rainfall_mm"].ge(0).all()
    assert first["rainfall_mm"].map(pd.notna).all()
    assert {"drought_2005", "drought_2011", "drought_2022", "wet_2018", "wet_2024"}.issubset(
        set(first["simulation_classification"])
    )


def test_missing_values_are_rejected_not_converted_to_zero():
    frame = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    frame.loc[0, "rainfall_mm"] = None
    with pytest.raises(ValueError, match="finite"):
        synthetic.persist(frame, conn=db.connect(":memory:"), output_path="data/processed/test-synthetic.parquet")


def test_persistence_is_idempotent_and_separate_from_real_indicator():
    conn = db.connect(":memory:")
    db.ensure_schema(conn)
    # The in-memory schema has no county seed; use the production warehouse for
    # the integration check, where the approved administrative rows exist.
    conn = db.connect()
    before = conn.execute("select count(*) from monthly_indicator").fetchone()[0]
    synthetic.persist(synthetic.generate(generated_at="2026-12-13T00:00:00+00:00"), conn=conn)
    synthetic.persist(synthetic.generate(generated_at="2026-12-13T00:00:00+00:00"), conn=conn)
    assert conn.execute("select count(*) from synthetic_rainfall").fetchone()[0] == 1944
    assert conn.execute("select count(*) from monthly_indicator").fetchone()[0] == before
    assert conn.execute("select count(*) from dataset_source where source_id = ?", [synthetic.SOURCE_ID]).fetchone()[0] == 1
    assert conn.execute("select count(*) from synthetic_rainfall where source_status <> 'SYNTHETIC'").fetchone()[0] == 0