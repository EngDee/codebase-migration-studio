"""Universal opportunity usability gate — single source of truth for production safety."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.discovery.registry import ACTIONABLE_RECORD_TYPES


def demo_mode_enabled() -> bool:
    """Sample/demo records are never production-genuine unless explicitly enabled."""
    if (os.getenv("GRANTPILOT_ENV") or "development").lower() == "production":
        return False
    return os.getenv("GRANTPILOT_DEMO_MODE", "false").lower() in ("1", "true", "yes")


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class GateResult:
    ok: bool
    reason: str | None = None
    code: str | None = None


def evaluate_opportunity(
    opp: Any,
    *,
    require_actionable: bool = True,
    allow_sample: bool | None = None,
    for_external_action: bool = False,
    now: datetime | None = None,
) -> GateResult:
    """Shared validation for list/detail/match/eligibility/draft/application/comms.

    Production actionable records must be verified, genuinely actionable, and not expired.
    Sample records require demo mode and are never allowed for external submit / funder email.
    """
    if opp is None:
        return GateResult(False, "Opportunity not found", "not_found")

    vs = (getattr(opp, "verification_status", None) or "").lower()
    rt = (getattr(opp, "record_type", None) or "other").lower()
    status = (getattr(opp, "status", None) or "active").lower()

    if status and status not in ("active", "open"):
        return GateResult(False, f"Opportunity status={status} is not active", "inactive")

    sample_ok = demo_mode_enabled() if allow_sample is None else allow_sample

    if vs == "sample":
        if for_external_action:
            return GateResult(
                False,
                "Sample records cannot be used for external submission or funder communication",
                "sample_external_forbidden",
            )
        if not sample_ok:
            return GateResult(
                False,
                "Sample records are disabled (set GRANTPILOT_DEMO_MODE=true for demos only)",
                "sample_disabled",
            )
        # Demo path: still require actionable classification for applications
        if require_actionable and rt not in ACTIONABLE_RECORD_TYPES:
            return GateResult(
                False,
                f"Sample record_type={rt} is not actionable",
                "not_actionable",
            )
        return GateResult(True)

    if vs != "verified":
        return GateResult(
            False,
            f"Opportunity is not verified (status={vs})",
            "not_verified",
        )

    if require_actionable and rt not in ACTIONABLE_RECORD_TYPES:
        return GateResult(
            False,
            f"Opportunity record_type={rt} is not actionable",
            "not_actionable",
        )

    deadline = _as_utc(getattr(opp, "deadline", None))
    if deadline is not None:
        current = now or datetime.now(timezone.utc)
        if deadline < current:
            return GateResult(False, "Opportunity deadline has passed", "expired")

    return GateResult(True)


def assert_opportunity_usable(
    opp: Any,
    *,
    require_actionable: bool = True,
    allow_sample: bool | None = None,
    for_external_action: bool = False,
) -> None:
    """Raise HTTPException-friendly ValueError when the opportunity fails the gate."""
    result = evaluate_opportunity(
        opp,
        require_actionable=require_actionable,
        allow_sample=allow_sample,
        for_external_action=for_external_action,
    )
    if not result.ok:
        raise ValueError(result.reason or "Opportunity not usable")


def opportunity_visible_in_list(opp: Any) -> bool:
    """Founder-facing list: verified actionable non-expired, or demo samples."""
    result = evaluate_opportunity(opp, require_actionable=True, for_external_action=False)
    return result.ok
