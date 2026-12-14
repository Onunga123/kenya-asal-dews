from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
FEATURES_DATA_DIR = DATA_DIR / "features"
CACHE_DATA_DIR = DATA_DIR / "cache"
EXTERNAL_DATA_DIR = DATA_DIR / "external"

MODELS_DIR = PROJECT_ROOT / "models"
MODEL_ARTIFACTS_DIR = MODELS_DIR / "artifacts"

COUNTIES = [
    "Turkana",
    "Marsabit",
    "Wajir",
    "Mandera",
    "Garissa",
    "Isiolo",
]

APP_NAME = "Kenya ASAL Drought Early Warning System"
APP_ENV = "development"

# IPC-CH API (Handoff Section 3/6; config/settings.py row of Table 5)
IPC_BASE_URL = "https://api.ipcinfo.org"
IPC_COUNTRY = "KE"
IPC_TYPE = "A"
IPC_CACHE_TTL_DAYS = 30
ADMIN_MAPPING_PATH = PROJECT_ROOT / "config" / "admin_mapping.csv"

# NDMA bulletin ingestion (Handoff Table 18 Order 4 / Table 34 ndma.py row /
# Table 110 TB1; source files per Blueprint Table 36). The real files have not
# been supplied as of 13 Dec 2026 -- see ndma.py's module docstring.
NDMA_RAW_DIR = RAW_DATA_DIR / "ndma"
NDMA_COUNTY_NAME = "Turkana"
NDMA_MONTHLY_CSV_NAME = "Turkana_Monthly_2024_2026_published_values.csv"
NDMA_DEKADAL_CSV_NAME = "Turkana_NDMA_Rainfall_Dekadal_Observations_2024_2026.csv"
NDMA_WORKBOOK_NAME = "Turkana_Real_Published_CHIRPS_NDMA_ERA5_2024_2026.xlsx"

# Documented analysis cutoff (Blueprint para 42, workbook cutoff 8 Dec 2026):
# November and December 2026 "may be preliminary" and December is explicitly
# a partial month that must not be compared to full-month totals. October
# 2026 is therefore the last month not flagged as preliminary.
DATA_THROUGH_YEAR = 2026
DATA_THROUGH_MONTH = 10
