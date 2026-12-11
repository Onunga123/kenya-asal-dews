"""Shared HTTP plumbing for ingestion: session, backoff, redaction, provenance.

Handoff Table 7 / Section 6 spec: a requests.Session with a UA and timeout;
exponential backoff (3 attempts, 2^n seconds, honouring Retry-After); a URL
redactor that masks "key=" query values before anything reaches a log; a
resumable file downloader with SHA-256; and a provenance writer that records
one dataset_source row per pull (name, org, URL host+path only, licence,
accessed_at, sha256, row_count, open_status) -- never the full URL with any
credential still in it.

download_file() is named in the Handoff's prose ("download_file() with hash")
but not in its terse function-list column alongside the other five; included
here since the prose is explicit about its purpose and chirps.py needs it.
"""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import requests

from config.logging_config import get_logger
from src.db import connect, upsert_rows

logger = get_logger(__name__)

USER_AGENT = "kenya-asal-dews/1.0 (+https://github.com/Onunga123/kenya-asal-dews)"
DEFAULT_TIMEOUT = 30  # seconds
MAX_ATTEMPTS = 3
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def get_session() -> requests.Session:
    """A requests.Session configured with the project's User-Agent."""
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def redact_url(url: str) -> str:
    """Mask any 'key=' query parameter value, for safe logging. Case-insensitive."""
    return re.sub(r"(?i)(key=)[^&]*", r"\1REDACTED", url)


def backoff(attempt: int, retry_after: str | None = None) -> float:
    """Seconds to wait before retrying `attempt` (1-indexed), honouring Retry-After."""
    if retry_after is not None:
        try:
            return float(retry_after)
        except ValueError:
            pass
    return float(2 ** attempt)


def fetch(
    url: str,
    session: requests.Session | None = None,
    max_attempts: int = MAX_ATTEMPTS,
    timeout: int = DEFAULT_TIMEOUT,
    sleep_fn=time.sleep,
    **kwargs: Any,
) -> requests.Response:
    """GET url with exponential backoff on retryable statuses (429, 5xx).

    sleep_fn is injectable so tests never actually sleep. Raises via
    raise_for_status() once every attempt is exhausted or on a non-retryable
    error status.
    """
    session = session or get_session()
    last_response: requests.Response | None = None
    for attempt in range(1, max_attempts + 1):
        response = session.get(url, timeout=timeout, **kwargs)
        if response.status_code not in RETRYABLE_STATUS:
            response.raise_for_status()
            return response
        last_response = response
        logger.warning(
            "Retryable status %s fetching %s (attempt %s/%s)",
            response.status_code, redact_url(url), attempt, max_attempts,
        )
        if attempt < max_attempts:
            sleep_fn(backoff(attempt, response.headers.get("Retry-After")))
    last_response.raise_for_status()
    return last_response  # pragma: no cover


def sha256_file(path: str | Path) -> str:
    """SHA-256 hex digest of a local file, read in 1 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(
    url: str,
    dest_path: str | Path,
    session: requests.Session | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Download url to dest_path. Resumable: writes to a .part file, renamed
    only on completion, so a half-downloaded file is never mistaken for a
    finished one. Skips the download if dest_path already exists and its size
    matches the server's Content-Length.
    """
    dest_path = Path(dest_path)
    session = session or get_session()

    head = session.head(url, timeout=timeout, allow_redirects=True)
    expected_size = int(head.headers.get("Content-Length", -1))

    if dest_path.exists() and expected_size >= 0 and dest_path.stat().st_size == expected_size:
        return {
            "path": str(dest_path),
            "bytes": dest_path.stat().st_size,
            "sha256": sha256_file(dest_path),
            "skipped": True,
        }

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    part_path = dest_path.with_suffix(dest_path.suffix + ".part")

    with session.get(url, timeout=timeout, stream=True) as response:
        response.raise_for_status()
        with open(part_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)

    part_path.replace(dest_path)
    return {
        "path": str(dest_path),
        "bytes": dest_path.stat().st_size,
        "sha256": sha256_file(dest_path),
        "skipped": False,
    }


def log_provenance(
    dataset_name: str,
    organisation: str,
    access_url: str,
    license: str,
    sha256: str,
    row_count: int,
    open_status: str,
    conn=None,
) -> str:
    """Write one dataset_source row (Handoff Section 10). access_url is
    redacted and reduced to host+path before it is ever persisted. Returns
    the generated source_id.
    """
    parsed = urlsplit(redact_url(access_url))
    host_and_path = f"{parsed.netloc}{parsed.path}"
    source_id = str(uuid.uuid4())
    upsert_rows(
        "dataset_source",
        [{
            "source_id": source_id,
            "dataset_name": dataset_name,
            "organisation": organisation,
            "access_url": host_and_path,
            "license": license,
            "accessed_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            "sha256": sha256,
            "row_count": row_count,
            "open_status": open_status,
        }],
        conn=conn or connect(),
    )
    return source_id