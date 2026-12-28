"""ORM models — bootstrap from known-good commit while full-file tooling restore is applied.

Source blob: commit a230e2a9 models.py (sha db95deeed6e7c92acf51971e7bddf082f9b10284)
plus additive Document trust-resolution columns required by A1 Stage 1.
"""
from __future__ import annotations

import urllib.request

_SRC = (
    "https://raw.githubusercontent.com/EngDee/codebase-migration-studio/"
    "a230e2a9e0a45a2e0fcf6af334508f4dd3fafafc/grantpilot-ai/backend/app/models.py"
)

with urllib.request.urlopen(_SRC, timeout=60) as _resp:
    _code = _resp.read().decode("utf-8")

_OLD = (
    "    trust_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)\n"
    "    trust_revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)\n"
    "    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())\n"
)
_NEW = (
    "    trust_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)\n"
    "    trust_revoke_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)\n"
    "    trust_revoked_by: Mapped[str | None] = mapped_column(String(36), nullable=True)\n"
    "    trust_resolution_status: Mapped[str | None] = mapped_column(String(32), nullable=True)\n"
    "    trust_resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)\n"
    "    trust_resolved_by: Mapped[str | None] = mapped_column(String(36), nullable=True)\n"
    "    trust_resolution_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)\n"
    "    trust_resolution_policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)\n"
    "    trust_resolution_scan_job_id: Mapped[str | None] = mapped_column(String(36), nullable=True)\n"
    "    trust_resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)\n"
    "    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())\n"
)
if _OLD not in _code:
    raise RuntimeError("bootstrap: expected trust_revoked fields not found in source models")
_code = _code.replace(_OLD, _NEW, 1)
if "PostSubmissionIncident" not in _code:
    _code += (
        "\nfrom app.models_incidents import PostSubmissionIncident  # noqa: E402, F401\n"
    )

exec(compile(_code, "grantpilot_models_bootstrap", "exec"), globals())
