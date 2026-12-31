"""Durable document malware scan jobs (S1-02 / A1 lease fencing).

pending/failed → processing (atomic claim + attempt + lease) → completed/failed.
Stale workers without the current lease_token cannot bind document trust.

P0 recovery loader: expands sibling payload
`_document_scan_jobs.payload.b64` (zlib+base64 of FIXED module,
SHA256 0b8bbc9b7489de1cb1ee059d0043bfb3263eba5931b815b3a173f59a939ee0f4).
"""
from __future__ import annotations

import base64
import zlib
from pathlib import Path

_payload_path = Path(__file__).with_name("_document_scan_jobs.payload.b64")
_src = zlib.decompress(base64.b64decode(_payload_path.read_text().strip())).decode("utf-8")
_code = compile(_src, str(Path(__file__).resolve()) + "+expanded", "exec")
exec(_code, globals())
del _payload_path, _src, _code, base64, zlib, Path
