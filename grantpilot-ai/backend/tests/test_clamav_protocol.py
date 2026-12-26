"""Strict ClamAV INSTREAM classification — unknown responses are never CLEAN."""
from datetime import datetime, timedelta, timezone

from app.services.scanner.clamav import (
    parse_clamd_instream_line,
    parse_clamd_version,
    signature_is_fresh,
)
from app.services.scanner.protocol import ScanOutcome


def test_exact_clean():
    assert parse_clamd_instream_line("stream: OK") == ScanOutcome.CLEAN


def test_exact_infected():
    assert parse_clamd_instream_line("stream: Eicar-Test-Signature FOUND") == ScanOutcome.INFECTED


def test_not_ok_is_not_clean():
    assert parse_clamd_instream_line("stream: NOT OK") == ScanOutcome.INVALID_RESPONSE


def test_unknown_empty_truncated_prefix():
    assert parse_clamd_instream_line("OK") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("stream:") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("stream: O") == ScanOutcome.INVALID_RESPONSE


def test_extra_trailing_data():
    raw = "stream: OK\nstream: Eicar FOUND\n"
    assert parse_clamd_instream_line(raw) == ScanOutcome.INVALID_RESPONSE


def test_error_line():
    assert parse_clamd_instream_line("stream: INSTREAM size limit exceeded ERROR") == ScanOutcome.ERROR


def test_version_parse_and_freshness():
    raw = "ClamAV 1.4.0/27400/Tue, 24 Dec 2026 08:00:00 +0000"
    engine, db, sig_at = parse_clamd_version(raw)
    assert engine == "1.4.0"
    assert db == "27400"
    assert sig_at is not None
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    assert signature_is_fresh(sig_at, now=now, max_age_hours=72) is True
    assert signature_is_fresh(sig_at, now=now + timedelta(days=30), max_age_hours=48) is False
    assert signature_is_fresh(None) is False
    assert parse_clamd_version("hello")[1] is None
