from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
FEATURES_DATA_DIR = DATA_DIR / "features"
CACHE_DATA_DIR = DATA_DIR / "cache"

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
