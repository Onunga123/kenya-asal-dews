import os

from dotenv import load_dotenv

from config.settings import PROJECT_ROOT

load_dotenv(PROJECT_ROOT / ".env")

APP_ENV = os.getenv("APP_ENV", "development")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

IPC_API_KEY = os.getenv("IPC_API_KEY")
CDSAPI_URL = os.getenv("CDSAPI_URL")
CDSAPI_KEY = os.getenv("CDSAPI_KEY")
