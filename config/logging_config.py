import logging
import os

from config.environment import LOG_LEVEL
from config.settings import PROJECT_ROOT

LOG_DIR = PROJECT_ROOT / "outputs" / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

LOG_FILE = LOG_DIR / "dews.log"

_SECRET_ENV_VARS = ("IPC_API_KEY", "CDSAPI_KEY")


class KeyRedactFilter(logging.Filter):
    """Redacts configured secret env var values from log records before they are emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        secrets = [os.environ.get(name) for name in _SECRET_ENV_VARS]
        secrets = [s for s in secrets if s]
        if secrets:
            message = record.getMessage()
            for secret in secrets:
                message = message.replace(secret, "***REDACTED***")
            record.msg = message
            record.args = ()
        return True


logging.basicConfig(
    level=getattr(logging, LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)

for handler in logging.getLogger().handlers:
    handler.addFilter(KeyRedactFilter())


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)