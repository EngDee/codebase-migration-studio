"""ORM models — static recovery payload (no network).

Decompresses the checked-in zlib/base64 modules into ordinary SQLAlchemy
model definitions at import time. This is an offline static recovery of
models.py after accidental truncation; it does not fetch source from GitHub.

Expanded source identity: sha256 f6a3f11ff4cb27b2d668803bc109736777e70c58557c6a8415f56876b64746f7
"""
from __future__ import annotations

import base64
import zlib

from app.mz0 import B as _B0
from app.mz1 import B as _B1
from app.mz2 import B as _B2
from app.mz3 import B as _B3

_src = zlib.decompress(base64.b64decode(_B0 + _B1 + _B2 + _B3)).decode("utf-8")
exec(compile(_src, "app/models.py", "exec"), globals())
