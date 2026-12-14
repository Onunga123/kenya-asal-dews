import hashlib

import numpy as np

from src import db
from src.ingestion import synthetic_ndma as synthetic


def test_generation_is_deterministic_complete_and_explicitly_synthetic():
    first = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    second = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    assert first.equals(second)
    assert len(first) == 6 * 36
    assert set(first["county_name"]) == set(synthetic.COUNTY_IDS)
    assert first.groupby("county_id").size().eq(36).all()
    assert first.groupby(["county_id", "year", "month"]).size().eq(1).all()
    assert set(first["reporting_period"]) == {f"{year}-{month:02d}" for year in range(2024, 2027) for month in range(1, 13)}
    assert first["source_status"].eq("SYNTHETIC").all()
    assert (~first["official_ndma_observation"]).all()
    assert first["official_source_url"].isna().all()
    assert first["archive_guid"].isna().all()
    assert first["generator_version"].eq(synthetic.GENERATOR_VERSION).all()
    assert first["random_seed"].eq(synthetic.RANDOM_SEED).all()
    numeric = ["simulated_rainfall_mm", "vegetation_condition_index", "water_availability_index", "livelihood_condition_index", "food_security_pressure_index"]
    assert np.isfinite(first[numeric].dropna()).all().all()
    assert first["reporting_complete"].eq(first["vegetation_condition_index"].notna()).all()
    assert (~first["reporting_complete"]).sum() == 6


def test_export_preserves_warning_and_no_official_identity():
    payload = synthetic.export_csv(synthetic.generate(generated_at="2026-12-13T00:00:00+00:00"))
    text = payload.decode("utf-8")
    assert "synthetic_warning" in text
    assert synthetic.WARNING in text
    assert "official_ndma_observation" in text
    assert "archive_guid" in text


def test_persistence_is_idempotent_isolated_and_provenance_integrity(tmp_path):
    conn = db.connect()
    db.ensure_schema(conn)
    before_real = conn.execute("SELECT count(*) FROM rainfall_observation").fetchone()[0]
    before_panel = conn.execute("SELECT count(*) FROM monthly_indicator").fetchone()[0]
    frame = synthetic.generate(generated_at="2026-12-13T00:00:00+00:00")
    first = synthetic.persist(frame, conn=conn, output_path=tmp_path / "synthetic_ndma.parquet")
    second = synthetic.persist(frame, conn=conn, output_path=tmp_path / "synthetic_ndma.parquet")
    assert first["sha256"] == second["sha256"] == hashlib.sha256(frame.to_csv(index=False).encode()).hexdigest()
    assert conn.execute("SELECT count(*) FROM synthetic_ndma").fetchone()[0] == 216
    assert conn.execute("SELECT count(*) FROM rainfall_observation").fetchone()[0] == before_real
    assert conn.execute("SELECT count(*) FROM monthly_indicator").fetchone()[0] == before_panel
    assert conn.execute("SELECT count(*) FROM synthetic_ndma WHERE source_status <> 'SYNTHETIC' OR official_ndma_observation").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM synthetic_ndma WHERE official_source_url IS NOT NULL OR archive_guid IS NOT NULL").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM dataset_source WHERE source_id = ?", [synthetic.SOURCE_ID]).fetchone()[0] == 1
    assert (tmp_path / "synthetic_ndma.parquet").exists()