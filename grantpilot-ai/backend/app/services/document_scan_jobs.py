"""Durable document malware scan jobs (S1-02 / A1 lease fencing).

pending/failed → processing (atomic claim + attempt + lease) → completed/failed.
Stale workers without the current lease_token cannot bind document trust.

P0 recovery loader: expands sibling payload parts p0..p3
(zlib+base64 of FIXED module SHA256 0b8bbc9b7489de1cb1ee059d0043bfb3263eba5931b815b3a173f59a939ee0f4).
"""
from __future__ import annotations

import base64
import zlib
from pathlib import Path

_base = Path(__file__).resolve().parent
_b64 = "".join(
    (_base / f"_document_scan_jobs.payload.p{i}.b64").read_text().strip()
    for i in range(4)
)
_src = zlib.decompress(base64.b64decode(_b64)).decode("utf-8")
_code = compile(_src, str(Path(__file__).resolve()) + "+expanded", "exec")
exec(_code, globals())
del _base, _b64, _src, _code, base64, zlib, Path
