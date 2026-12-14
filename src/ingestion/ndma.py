"""NDMA bulletin ingestion -- loads the author's real extraction files into
rainfall_observation (Handoff Table 18 Order 4 / Table 34 ndma.py row /
Table 54 Step 4 / Table 110 TB1).

Expected real source files (Blueprint Table 36's own data audit -- these
exact names, shapes and column names come from that audit, not a guess):
- Turkana_Monthly_2024_2026_published_values.csv: 36 rows x 14 columns,
  Turkana County only, 2024-01 to 2026-12. Documented columns:
  NDMA_bulletin_reported_rainfall_mm (8/36 non-null), NDMA_long_term_average_mm
  (6/36 non-null), NDMA_drought_phase (1/36 non-null: "Normal - worsening",
  June 2026 -- out of scope here, see note below), CHIRPS_v3_direct_monthly_
  county_mean_mm (blank by design, 0/36), five ERA5 columns (blank by design,
  0/36), and a Data_status field (4 status strings). The remaining ~4 columns
  of the 14 are not individually named in the audit; this loader only reads
  the columns documented above plus a Year/Month pair (see _derive_year_month)
  and fails loudly, never guesses, if an expected column is absent.
- Turkana_NDMA_Rainfall_Dekadal_Observations_2024_2026.csv: 25 rows x 7
  columns, Turkana County only, 2024-05 to 2026-06 ("5 monthly totals, 16
  dekadal values, 4 complete dekad-months"). Documented columns:
  Rainfall_mm_reported, LTA_mm_reported, Period (Dekad 1/Dekad 2/Dekad
  3/Monthly), Source_URL, Extraction_note, plus a Year/Month pair.
- Turkana_Real_Published_CHIRPS_NDMA_ERA5_2024_2026.xlsx: a curated workbook
  combining both CSVs (4 sheets: 36x14, 25x7, 9x2 quality notes, 14x3
  sources); located by sheet column-shape, since sheet names are not given
  in the audit.

**Status as of 13 Dec 2026: none of these three files has been supplied to
this project.** run() therefore cannot be live-accepted yet; its unit tests
use synthetic fixtures that precisely reproduce the documented real-data
characteristics (the exact August 2025 conflict: dekads 6.26 + 14.97 + 6.55
= 27.78mm vs a stated total of 16.38mm; the four reconciling months Dec
2025/Jan 2026/Feb 2026/Jun 2026; the incomplete April 2025 case) -- this is
disclosed test-fixture data for TDD, never a substitute for the real pull.

Destination: the existing rainfall_observation table (obs_id, county_id,
year, month, period, rainfall_mm_reported, lta_mm_reported, quality_flag,
source_url) -- no schema change. NDMA does NOT write to the labels table;
that is build_labels.py's job (Table 18 Step 9/11), out of scope here. The
single documented NDMA_drought_phase string (June 2026, "Normal -
worsening") has no column in rainfall_observation and is deliberately not
persisted by this module -- Table 74's ERD confirms rainfall_observation has
no drought_phase column.

Blanks are never coerced to zero (Blueprint para 39: "blank is not zero") --
a blank CSV cell becomes SQL NULL, never 0.0.

Cross-source conflicts: the monthly survey CSV and the dekadal CSV can both
report a "Monthly" value for the same (year, month), and rainfall_observation
has only one row per (county_id, year, month, period). Where both sources
cover a month, the dekadal CSV's own stated total is kept (it is the more
detailed, bulletin-level extraction underlying the dekad breakdown); if the
two sources disagree beyond tolerance, the conflict is recorded in
quality_flag, never silently dropped.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

import pandas as pd

from config.logging_config import get_logger
from config.settings import (
    NDMA_DEKADAL_CSV_NAME,
    NDMA_COUNTY_NAME,
    NDMA_MONTHLY_CSV_NAME,
    NDMA_RAW_DIR,
    NDMA_WORKBOOK_NAME,
)
from src import db
from src.ingestion import utils
from src.preprocessing import quality_checks as qc

logger = get_logger(__name__)

REQUIRED_MONTHLY_COLUMNS = {
    "NDMA_bulletin_reported_rainfall_mm",
    "NDMA_long_term_average_mm",
    "Data_status",
}
REQUIRED_DEKADAL_COLUMNS = {
    "Rainfall_mm_reported", "LTA_mm_reported", "Period", "Source_URL",
}
VALID_PERIODS = {"Dekad 1", "Dekad 2", "Dekad 3", "Monthly"}
CROSS_SOURCE_CONFLICT_FLAG = "cross_source_conflict"


class NdmaSourceFilesNotFoundError(FileNotFoundError):
    """Raised when none of the three documented source files are present."""


class NdmaColumnMismatchError(ValueError):
    """Raised when a supplied file is missing a documented required column,
    or no Year/Month pair can be derived -- never silently worked around."""


# ---------------------------------------------------------------------------
# Locating and loading the source files
# ---------------------------------------------------------------------------

def find_source_files(data_dir: Path | None = None) -> dict[str, Path]:
    """Looks for the two CSVs, or failing that the workbook, under data_dir
    (default NDMA_RAW_DIR). Raises NdmaSourceFilesNotFoundError naming every
    expected filename if none is present -- this is the disclosed blocker,
    not a guess."""
    data_dir = Path(data_dir) if data_dir is not None else NDMA_RAW_DIR
    monthly = data_dir / NDMA_MONTHLY_CSV_NAME
    dekadal = data_dir / NDMA_DEKADAL_CSV_NAME
    workbook = data_dir / NDMA_WORKBOOK_NAME

    if monthly.exists() and dekadal.exists():
        return {"monthly_csv": monthly, "dekadal_csv": dekadal}
    if workbook.exists():
        return {"workbook": workbook}
    raise NdmaSourceFilesNotFoundError(
        f"None of the documented NDMA source files were found under {data_dir}. "
        f"Expected either both {NDMA_MONTHLY_CSV_NAME!r} and "
        f"{NDMA_DEKADAL_CSV_NAME!r}, or {NDMA_WORKBOOK_NAME!r}. "
        "These real files have not yet been supplied to this project "
        "(see src/ingestion/ndma.py's module docstring)."
    )


def _require_columns(df: pd.DataFrame, required: set[str], source_name: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise NdmaColumnMismatchError(
            f"{source_name} is missing documented column(s) {sorted(missing)}. "
            f"Columns present: {sorted(df.columns)}"
        )


_YEAR_MONTH_STRING_RE = re.compile(r"^(?P<year>\d{4})-(?P<month>\d{1,2})$")


def _derive_year_month(df: pd.DataFrame, source_name: str) -> pd.DataFrame:
    """Returns df with integer 'Year' and 'Month' columns, derived either
    from existing Year/Month columns or from a single 'YYYY-MM'-formatted
    column (tried under the names Year_Month, Month, Date). Raises loudly,
    never guesses, if neither pattern is found."""
    df = df.copy()
    if "Year" in df.columns and "Month_Number" in df.columns:
        df["Year"] = df["Year"].astype(int)
        df["Month"] = df["Month_Number"].astype(int)
        return df
    if "Year" in df.columns and "Month" in df.columns:
        df["Year"] = df["Year"].astype(int)
        numeric_month = pd.to_numeric(df["Month"], errors="coerce")
        if numeric_month.notna().all():
            df["Month"] = numeric_month.astype(int)
        else:
            named_month = pd.to_datetime(
                df["Month"].astype(str).str.strip(), format="%B", errors="coerce"
            ).dt.month
            if not named_month.notna().all():
                raise NdmaColumnMismatchError(
                    f"{source_name}: Month contains non-numeric and non-month-name values"
                )
            df["Month"] = named_month.astype(int)
        return df

    for candidate in ("Year_Month", "Month", "Date"):
        if candidate in df.columns:
            parsed = df[candidate].astype(str).str.strip().str.extract(_YEAR_MONTH_STRING_RE)
            if parsed["year"].notna().all() and parsed["month"].notna().all():
                df["Year"] = parsed["year"].astype(int)
                df["Month"] = parsed["month"].astype(int)
                return df

    raise NdmaColumnMismatchError(
        f"{source_name}: could not derive a Year/Month pair. Expected either "
        "'Year' and 'Month' columns, or one of 'Year_Month'/'Month'/'Date' "
        "formatted as 'YYYY-MM'. Columns present: " + str(sorted(df.columns))
    )


def load_monthly_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    _require_columns(df, REQUIRED_MONTHLY_COLUMNS, path.name)
    return _derive_year_month(df, path.name)


def load_dekadal_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    _require_columns(df, REQUIRED_DEKADAL_COLUMNS, path.name)
    df = _derive_year_month(df, path.name)
    df["Period"] = df["Period"].replace({"Monthly (reported)": "Monthly"})
    bad_periods = set(df["Period"].unique()) - VALID_PERIODS
    if bad_periods:
        raise NdmaColumnMismatchError(
            f"{path.name}: Period column contains undocumented value(s) {sorted(bad_periods)}; "
            f"expected only {sorted(VALID_PERIODS)}"
        )
    return df


def _find_sheet_by_columns(sheets: dict[str, pd.DataFrame], required: set[str]) -> pd.DataFrame | None:
    for df in sheets.values():
        if required <= set(df.columns):
            return df
    return None


def load_workbook(path: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Locates the monthly and dekadal sheets by their documented column
    sets (sheet names are not given in the audit) and returns them in the
    same shape load_monthly_csv/load_dekadal_csv do."""
    sheets = pd.read_excel(path, sheet_name=None)
    monthly = _find_sheet_by_columns(sheets, REQUIRED_MONTHLY_COLUMNS)
    dekadal = _find_sheet_by_columns(sheets, REQUIRED_DEKADAL_COLUMNS)
    if monthly is None or dekadal is None:
        raise NdmaColumnMismatchError(
            f"{path.name}: could not locate both a monthly-shaped sheet "
            f"(needs {sorted(REQUIRED_MONTHLY_COLUMNS)}) and a dekadal-shaped "
            f"sheet (needs {sorted(REQUIRED_DEKADAL_COLUMNS)}) among sheets "
            f"{list(sheets.keys())}"
        )
    monthly = _derive_year_month(monthly, f"{path.name} (monthly sheet)")
    dekadal = _derive_year_month(dekadal, f"{path.name} (dekadal sheet)")
    return monthly, dekadal


# ---------------------------------------------------------------------------
# Row construction
# ---------------------------------------------------------------------------

def _clean(value: Any) -> Any:
    """Blank/NaN -> None (blanks are never coerced to zero); everything else
    passed through unchanged."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str) and value.strip() == "":
        return None
    return value


def _monthly_rows(df: pd.DataFrame, county_id: str) -> dict[tuple[int, int], dict[str, Any]]:
    """One candidate Monthly-period row per (year, month) that has a
    bulletin rainfall or LTA value -- keyed for the cross-source merge."""
    rows: dict[tuple[int, int], dict[str, Any]] = {}
    for _, record in df.iterrows():
        rainfall = _clean(record.get("NDMA_bulletin_reported_rainfall_mm"))
        lta = _clean(record.get("NDMA_long_term_average_mm"))
        if rainfall is None and lta is None:
            continue
        year, month = int(record["Year"]), int(record["Month"])
        rows[(year, month)] = {
            "obs_id": str(uuid.uuid4()), "county_id": county_id, "year": year,
            "month": month, "period": "Monthly",
            "rainfall_mm_reported": rainfall, "lta_mm_reported": lta,
            "quality_flag": None, "source_url": None,
        }
    return rows


def _dekadal_rows(df: pd.DataFrame, county_id: str) -> dict[tuple[int, int, str], dict[str, Any]]:
    rows: dict[tuple[int, int, str], dict[str, Any]] = {}
    for _, record in df.iterrows():
        year, month, period = int(record["Year"]), int(record["Month"]), record["Period"]
        rows[(year, month, period)] = {
            "obs_id": str(uuid.uuid4()), "county_id": county_id, "year": year,
            "month": month, "period": period,
            "rainfall_mm_reported": _clean(record.get("Rainfall_mm_reported")),
            "lta_mm_reported": _clean(record.get("LTA_mm_reported")),
            "quality_flag": None,
            "source_url": _clean(record.get("Source_URL")),
        }
    return rows


def _merge_monthly_sources(
    monthly_survey: dict[tuple[int, int], dict[str, Any]],
    dekadal_rows: dict[tuple[int, int, str], dict[str, Any]],
    tolerance: float = qc.DEKAD_SUM_TOLERANCE_MM,
) -> list[dict[str, Any]]:
    """Resolves any (year, month) covered by both the monthly survey and the
    dekadal CSV's own Monthly row. Prefers the dekadal CSV's value (the more
    detailed, bulletin-level extraction); if both exist and disagree beyond
    tolerance, keeps the dekadal value and flags the conflict rather than
    silently picking one. Never drops the monthly-survey-only months."""
    dekadal_monthly = {
        (y, m): row for (y, m, p), row in dekadal_rows.items() if p == "Monthly"
    }
    merged: dict[tuple[int, int], dict[str, Any]] = dict(monthly_survey)
    for key, dekadal_row in dekadal_monthly.items():
        survey_row = monthly_survey.get(key)
        if survey_row is None:
            merged[key] = dekadal_row
            continue
        survey_val = survey_row["rainfall_mm_reported"]
        dekadal_val = dekadal_row["rainfall_mm_reported"]
        row = dict(dekadal_row)
        if survey_val is not None and dekadal_val is not None and abs(survey_val - dekadal_val) > tolerance:
            row["quality_flag"] = CROSS_SOURCE_CONFLICT_FLAG
            logger.warning(
                "NDMA cross-source conflict at %s-%02d: monthly survey=%.2fmm vs "
                "dekadal-stated=%.2fmm (kept dekadal value, flagged)",
                key[0], key[1], survey_val, dekadal_val,
            )
        merged[key] = row
    return list(merged.values())


def build_rows(monthly_df: pd.DataFrame, dekadal_df: pd.DataFrame, county_id: str) -> list[dict[str, Any]]:
    """Builds every rainfall_observation row from the two loaded frames:
    dekad rows verbatim, plus a resolved set of Monthly rows merged from
    both sources (see _merge_monthly_sources)."""
    monthly_survey = _monthly_rows(monthly_df, county_id)
    dekadal_rows = _dekadal_rows(dekadal_df, county_id)
    dekad_only_rows = [row for (y, m, p), row in dekadal_rows.items() if p != "Monthly"]
    monthly_rows = _merge_monthly_sources(monthly_survey, dekadal_rows)
    return dekad_only_rows + monthly_rows


# ---------------------------------------------------------------------------
# Load-time quality checks (reuses src.preprocessing.quality_checks)
# ---------------------------------------------------------------------------

def _apply_load_time_checks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs the dekad-sum cross-check per (county_id, year, month) group at
    load time and flags (never alters) any mismatch, on top of whatever
    cross-source conflict _merge_monthly_sources already flagged."""
    by_group: dict[tuple[str, int, int], dict[str, dict[str, Any]]] = {}
    for row in rows:
        key = (row["county_id"], row["year"], row["month"])
        by_group.setdefault(key, {})[row["period"]] = row

    for (_, year, month), by_period in by_group.items():
        monthly = by_period.get("Monthly")
        result = qc.check_dekad_sum(
            by_period.get("Dekad 1", {}).get("rainfall_mm_reported"),
            by_period.get("Dekad 2", {}).get("rainfall_mm_reported"),
            by_period.get("Dekad 3", {}).get("rainfall_mm_reported"),
            monthly["rainfall_mm_reported"] if monthly else None,
        )
        if result["status"] == "flagged" and monthly is not None:
            existing = monthly["quality_flag"] or ""
            if qc.DEKAD_SUM_MISMATCH_FLAG not in existing:
                monthly["quality_flag"] = (
                    f"{existing};{qc.DEKAD_SUM_MISMATCH_FLAG}" if existing
                    else qc.DEKAD_SUM_MISMATCH_FLAG
                )
            logger.warning(
                "NDMA dekad-sum conflict at %s-%02d: dekads sum to %.2fmm, "
                "stated total is %.2fmm (kept stated total, flagged, not fixed)",
                year, month, result["computed_sum"], result["stated_total"],
            )
        for row in by_period.values():
            if not qc.check_rainfall_non_negative(row["rainfall_mm_reported"]):
                raise NdmaColumnMismatchError(
                    f"Negative rainfall_mm_reported at {row['county_id']} "
                    f"{row['year']}-{row['month']:02d} {row['period']}: "
                    f"{row['rainfall_mm_reported']} -- refusing to load"
                )
    return rows


# ---------------------------------------------------------------------------
# run()
# ---------------------------------------------------------------------------

def run(
    data_dir: Path | None = None,
    conn=None,
    county_name: str = NDMA_COUNTY_NAME,
) -> dict[str, Any]:
    """Loads NDMA's bulletin extraction into rainfall_observation.

    Raises NdmaSourceFilesNotFoundError immediately if none of the three
    documented source files is present -- this is the honest, disclosed
    behaviour per the "do not substitute synthetic data for real
    observations" requirement; there is no fallback path.
    """
    conn = conn or db.connect()
    db.ensure_schema(conn)

    located = find_source_files(data_dir)
    if "workbook" in located:
        monthly_df, dekadal_df = load_workbook(located["workbook"])
        source_paths = [located["workbook"]]
    else:
        monthly_df = load_monthly_csv(located["monthly_csv"])
        dekadal_df = load_dekadal_csv(located["dekadal_csv"])
        source_paths = [located["monthly_csv"], located["dekadal_csv"]]

    county_row = conn.execute(
        "SELECT county_id FROM county WHERE adm1_name = ?", [county_name]
    ).fetchone()
    if county_row is None:
        raise NdmaColumnMismatchError(
            f"No county row found for adm1_name={county_name!r}; cannot resolve county_id"
        )
    county_id = county_row[0]

    rows = build_rows(monthly_df, dekadal_df, county_id)
    rows = _apply_load_time_checks(rows)

    written = db.upsert_rows("rainfall_observation", rows, conn=conn)

    source_ids = []
    for path in source_paths:
        source_ids.append(utils.log_provenance(
            dataset_name=f"ndma_{path.stem.lower()}",
            organisation="NDMA Kenya (author extraction)",
            access_url=str(path),
            license=None,
            sha256=utils.sha256_file(path),
            row_count=len(rows),
            open_status="restricted",
            conn=conn,
        ))

    conflicts = sorted(
        {(r["year"], r["month"]) for r in rows if r["quality_flag"]}
    )
    return {
        "rows_written": written,
        "county_id": county_id,
        "source_files": [str(p) for p in source_paths],
        "source_ids": source_ids,
        "months_flagged": [f"{y}-{m:02d}" for y, m in conflicts],
    }


# ---------------------------------------------------------------------------
# Monthly bulletin view (Table 34: "build monthly bulletin view with dekad-
# completeness flags") -- a read-only report over rainfall_observation, not
# a new table.
# ---------------------------------------------------------------------------

def monthly_bulletin_view(conn=None, county_id: str | None = None) -> pd.DataFrame:
    """Returns one row per (county_id, year, month) with: the three dekad
    values if present, the stated Monthly total if present, whether all
    three dekads are present (dekads_complete), and whether the dekad sum
    reconciles with the stated total (reconciles, None if not checkable)."""
    conn = conn or db.connect()
    where = "WHERE county_id = ?" if county_id else ""
    params = [county_id] if county_id else []
    df = conn.execute(
        f"SELECT county_id, year, month, period, rainfall_mm_reported, quality_flag "
        f"FROM rainfall_observation {where}",
        params,
    ).fetchdf()
    df = df.astype(object).where(pd.notnull(df), None)

    records = []
    for (county, year, month), group in df.groupby(["county_id", "year", "month"]):
        by_period = dict(zip(group["period"], group["rainfall_mm_reported"]))
        monthly_flag = group.loc[group["period"] == "Monthly", "quality_flag"]
        result = qc.check_dekad_sum(
            by_period.get("Dekad 1"), by_period.get("Dekad 2"),
            by_period.get("Dekad 3"), by_period.get("Monthly"),
        )
        records.append({
            "county_id": county, "year": int(year), "month": int(month),
            "dekad_1": by_period.get("Dekad 1"), "dekad_2": by_period.get("Dekad 2"),
            "dekad_3": by_period.get("Dekad 3"), "monthly_total": by_period.get("Monthly"),
            "dekads_complete": result["status"] != "incomplete",
            "reconciles": {"pass": True, "flagged": False}.get(result["status"]),
            "quality_flag": monthly_flag.iloc[0] if not monthly_flag.empty else None,
        })
    columns = ["county_id", "year", "month", "dekad_1", "dekad_2", "dekad_3",
               "monthly_total", "dekads_complete", "reconciles", "quality_flag"]
    if not records:
        return pd.DataFrame(columns=columns)
    return (
        pd.DataFrame.from_records(records, columns=columns)
        .sort_values(["county_id", "year", "month"])
        .reset_index(drop=True)
    )
