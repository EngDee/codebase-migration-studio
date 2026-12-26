"""Strict ClamAV protocol normalization — unknown / stale never yield CLEAN."""
from datetime import datetime, timedelta, timezone

from app.services.scanner.clamav import (
    normalize_clamd_response,
    parse_clamd_instream_line,
    parse_clamd_version,
    parse_signature_datetime,
    signature_is_fresh,
)
from app.services.scanner.protocol import ScanOutcome


def test_exact_clean():
    assert parse_clamd_instream_line("stream: OK") == ScanOutcome.CLEAN


def test_exact_clean_with_nul_terminator():
    assert parse_clamd_instream_line("stream: OK\x00") == ScanOutcome.CLEAN
    assert parse_clamd_instream_line(b"stream: OK\x00") == ScanOutcome.CLEAN


def test_exact_infected():
    assert parse_clamd_instream_line("stream: Eicar-Test-Signature FOUND") == ScanOutcome.INFECTED


def test_found_with_nul():
    assert parse_clamd_instream_line("stream: Win.Test.EICAR_HDB-1 FOUND\x00") == ScanOutcome.INFECTED


def test_not_ok_is_not_clean():
    assert parse_clamd_instream_line("stream: NOT OK") == ScanOutcome.INVALID_RESPONSE


def test_unknown_empty_truncated_prefix():
    assert parse_clamd_instream_line("OK") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line(None) == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("stream:") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("stream: O") == ScanOutcome.INVALID_RESPONSE


def test_extra_trailing_data():
    raw = "stream: OK\nstream: Eicar FOUND\n"
    assert parse_clamd_instream_line(raw) == ScanOutcome.INVALID_RESPONSE


def test_error_line():
    assert parse_clamd_instream_line("stream: INSTREAM size limit exceeded ERROR") == ScanOutcome.ERROR


def test_malformed_truncated():
    assert parse_clamd_instream_line("stream: OK partial") == ScanOutcome.INVALID_RESPONSE
    assert parse_clamd_instream_line("stream: FOUND") == ScanOutcome.INVALID_RESPONSE


def test_normalize_strips_nul():
    assert normalize_clamd_response("ClamAV 1.5.5/28222/Sat Dec 26 07:54:57 2026\x00") == (
        "ClamAV 1.5.5/28222/Sat Dec 26 07:54:57 2026"
    )
    assert normalize_clamd_response(b"stream: OK\x00") == "stream: OK"


def test_version_ctime_format_with_nul():
    """Real clamd VERSION shape (ctime date + NUL terminator)."""
    raw = "ClamAV 1.5.5/28222/Sat Dec 26 07:54:57 2026\x00"
    engine, db, sig_at, date_raw = parse_clamd_version(raw)
    assert engine == "1.5.5"
    assert db == "28222"
    assert date_raw == "Sat Dec 26 07:54:57 2026"
    assert sig_at is not None
    assert sig_at == datetime(2026, 12, 26, 7, 54, 57, tzinfo=timezone.utc)
    now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=timezone.utc)
    assert signature_is_fresh(sig_at, now=now, max_age_hours=720) is True


def test_version_without_nul():
    raw = "ClamAV 1.4.0/27400/Tue Dec 24 08:00:00 2026"
    engine, db, sig_at, date_raw = parse_clamd_version(raw)
    assert engine == "1.4.0"
    assert db == "27400"
    assert sig_at is not None
    assert date_raw is not None


def test_version_rfc2822_still_works():
    raw = "ClamAV 1.4.0/27400/Tue, 24 Dec 2026 08:00:00 +0000"
    engine, db, sig_at, _ = parse_clamd_version(raw)
    assert engine == "1.4.0"
    assert db == "27400"
    assert sig_at is not None
    now = datetime(2026, 12, 25, tzinfo=timezone.utc)
    assert signature_is_fresh(sig_at, now=now, max_age_hours=72) is True


def test_version_missing_date_field():
    engine, db, sig_at, date_raw = parse_clamd_version("ClamAV 1.5.5")
    assert engine is not None
    assert db is None
    assert sig_at is None
    assert date_raw is None
    assert signature_is_fresh(sig_at) is False


def test_version_malformed_date():
    engine, db, sig_at, date_raw = parse_clamd_version("ClamAV 1.5.5/28222/not-a-real-date")
    assert engine == "1.5.5"
    assert db == "28222"
    assert date_raw == "not-a-real-date"
    assert sig_at is None
    assert signature_is_fresh(None) is False


def test_stale_signature_not_fresh():
    sig_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)
    assert signature_is_fresh(sig_at, now=now, max_age_hours=168) is False


def test_future_implausible_signature_not_fresh():
    now = datetime(2026, 12, 26, tzinfo=timezone.utc)
    future = now + timedelta(days=30)
    assert signature_is_fresh(future, now=now, max_age_hours=720) is False
    # One hour skew allowed
    mild = now + timedelta(minutes=30)
    assert signature_is_fresh(mild, now=now, max_age_hours=720) is True


def test_parse_signature_datetime_empty():
    assert parse_signature_datetime(None) is None
    assert parse_signature_datetime("") is None
    assert parse_signature_datetime("   ") is None


def test_clean_requires_fresh_metadata_policy_documented():
    """Documented contract: CLEAN path must not treat missing date as fresh."""
    assert signature_is_fresh(None) is False
    engine, db, sig_at, _ = parse_clamd_version("garbage")
    assert sig_at is None
    assert signature_is_fresh(sig_at) is False
