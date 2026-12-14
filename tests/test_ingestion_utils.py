"""Tests for src/ingestion/utils.py, per Handoff's stated minimum: redact_url
hides key; backoff unit test with mocked 429. Extended to cover every function.
"""
import hashlib
import time
from unittest.mock import MagicMock

import pytest

from src.ingestion import utils
from src import db as db_module


def test_redact_url_hides_key():
    url = "https://example.com/api?key=SUPERSECRET123&other=1"
    redacted = utils.redact_url(url)
    assert "SUPERSECRET123" not in redacted
    assert "key=REDACTED" in redacted
    assert "other=1" in redacted


def test_redact_url_case_insensitive_and_no_key_present():
    assert "KEY=REDACTED" in utils.redact_url("https://x.com/?KEY=abc")
    plain = "https://x.com/path?other=1"
    assert utils.redact_url(plain) == plain


@pytest.mark.parametrize("name", ["api_key", "Authorization", "password", "access_token", "refresh-token"])
def test_redact_url_masks_sensitive_query_values(name):
    value = "SYNTHETIC_SECRET_VALUE"
    redacted = utils.redact_url(f"https://example.com/path?{name}={value}&safe=1")
    assert value not in redacted
    assert "safe=1" in redacted


def test_redact_url_masks_embedded_credentials():
    redacted = utils.redact_url("https://synthetic-user:SYNTHETIC_PASSWORD@example.com/data")
    assert "SYNTHETIC_PASSWORD" not in redacted
    assert "REDACTED:REDACTED@" in redacted


def test_validate_download_url_rejects_unsafe_destinations(monkeypatch):
    monkeypatch.setattr(utils.socket, "getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))])
    assert utils.validate_download_url("https://www.geoboundaries.org/file", approved_hosts={"www.geoboundaries.org"})
    for url in ("http://www.geoboundaries.org/file", "https://unexpected.example/file", "https://user:pass@www.geoboundaries.org/file", "not a url"):
        with pytest.raises(ValueError):
            utils.validate_download_url(url, approved_hosts={"www.geoboundaries.org"})


def test_download_validates_redirect_and_rejects_downgrade(monkeypatch, tmp_path):
    monkeypatch.setattr(utils.socket, "getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))])
    session = MagicMock()
    session.request.return_value = MagicMock(status_code=302, headers={"Location": "http://www.geoboundaries.org/file"})
    with pytest.raises(ValueError, match="HTTPS"):
        utils.download_file("https://www.geoboundaries.org/file", tmp_path / "x", session=session)
    assert session.request.call_count == 1


def test_download_rejects_private_redirect_before_request(monkeypatch, tmp_path):
    monkeypatch.setattr(utils.socket, "getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))] if args[0] == "www.geoboundaries.org" else [(None, None, None, None, ("127.0.0.1", 443))])
    session = MagicMock()
    session.request.return_value = MagicMock(status_code=302, headers={"Location": "https://data.chc.ucsb.edu/file"})
    with pytest.raises(ValueError, match="internal"):
        utils.download_file("https://www.geoboundaries.org/file", tmp_path / "x", session=session)
    assert session.request.call_count == 1


def test_redirect_loop_and_limit_are_rejected(monkeypatch):
    monkeypatch.setattr(utils.socket, "getaddrinfo", lambda *args, **kwargs: [(None, None, None, None, ("93.184.216.34", 443))])
    session = MagicMock()
    session.request.side_effect = [
        MagicMock(status_code=302, headers={"Location": "https://www.geoboundaries.org/a"}),
        MagicMock(status_code=302, headers={"Location": "https://www.geoboundaries.org/b"}),
        MagicMock(status_code=302, headers={"Location": "https://www.geoboundaries.org/a"}),
    ]
    with pytest.raises(ValueError, match="loop"):
        utils._request_with_redirects("HEAD", "https://www.geoboundaries.org/start", session=session, timeout=1)
    assert session.request.call_count == 3


def test_backoff_exponential_and_retry_after():
    assert utils.backoff(1) == 2.0
    assert utils.backoff(2) == 4.0
    assert utils.backoff(3) == 8.0
    assert utils.backoff(1, retry_after="5") == 5.0
    assert utils.backoff(1, retry_after="not-a-number") == 2.0


def test_fetch_retries_on_429_then_succeeds():
    responses = [MagicMock(status_code=429, headers={}) for _ in range(2)]
    ok = MagicMock(status_code=200, headers={})
    ok.raise_for_status = MagicMock()
    responses.append(ok)

    session = MagicMock()
    session.get.side_effect = responses

    sleeps = []
    result = utils.fetch(
        "https://example.com/data",
        session=session,
        sleep_fn=lambda s: sleeps.append(s),
    )
    assert result is ok
    assert session.get.call_count == 3
    assert sleeps == [2.0, 4.0]


def test_fetch_exhausts_attempts_and_raises():
    bad = MagicMock(status_code=503, headers={})
    bad.raise_for_status.side_effect = Exception("HTTP 503")
    session = MagicMock()
    session.get.return_value = bad

    with pytest.raises(Exception):
        utils.fetch(
            "https://example.com/data",
            session=session,
            max_attempts=3,
            sleep_fn=lambda s: None,
        )
    assert session.get.call_count == 3


def test_fetch_non_retryable_status_raises_immediately():
    bad = MagicMock(status_code=404, headers={})
    bad.raise_for_status.side_effect = Exception("HTTP 404")
    session = MagicMock()
    session.get.return_value = bad

    with pytest.raises(Exception):
        utils.fetch("https://example.com/missing", session=session, sleep_fn=lambda s: None)
    assert session.get.call_count == 1


def test_sha256_file(tmp_path):
    f = tmp_path / "x.txt"
    f.write_bytes(b"hello world")
    expected = hashlib.sha256(b"hello world").hexdigest()
    assert utils.sha256_file(f) == expected


def test_download_file_full_then_skip(tmp_path):
    content = b"x" * 1000
    dest = tmp_path / "out.bin"

    def make_session():
        session = MagicMock()
        head_resp = MagicMock(status_code=200, headers={"Content-Length": str(len(content))})
        get_resp = MagicMock(status_code=200, headers={})
        get_resp.raise_for_status = MagicMock()
        get_resp.iter_content.return_value = [content]
        get_resp.__enter__ = lambda s: get_resp
        get_resp.__exit__ = lambda s, *a: None
        session.request.side_effect = [head_resp, get_resp]
        return session

    session1 = make_session()
    result1 = utils.download_file("https://www.geoboundaries.org/f.bin", dest, session=session1)
    assert result1["skipped"] is False
    assert dest.exists()
    assert dest.stat().st_size == len(content)
    assert not dest.with_suffix(dest.suffix + ".part").exists()

    session2 = make_session()
    result2 = utils.download_file("https://www.geoboundaries.org/f.bin", dest, session=session2)
    assert result2["skipped"] is True
    assert session2.request.call_count == 1


def test_log_provenance_redacts_and_trims_url():
    conn = db_module.connect(":memory:#test_log_provenance")
    db_module.ensure_schema(conn)
    source_id = utils.log_provenance(
        dataset_name="chirps_v3",
        organisation="CHC",
        access_url="https://data.chc.ucsb.edu/path/file.tif?key=SECRET",
        license="CC BY 4.0",
        sha256="abc123",
        row_count=12,
        open_status="open",
        conn=conn,
    )
    row = conn.execute(
        "SELECT access_url FROM dataset_source WHERE source_id = ?", [source_id]
    ).fetchone()
    assert "SECRET" not in row[0]
    assert row[0] == "data.chc.ucsb.edu/path/file.tif"