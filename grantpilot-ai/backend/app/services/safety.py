"""Non-negotiable operational safety invariants for GrantPilot.

1. External submit / funder email requires a *consumed* approved token
   (atomic consume via workflow.consume_approval_for_external_action).
2. No automated third-party portal posting — ever in v1 workers/API.
3. CI and default scheduled discovery stay offline (fixtures only) unless
   GRANTPILOT_DISCOVERY_LIVE is explicitly enabled.
"""
from __future__ import annotations

import os
from typing import Final

# Actions that may never run without prior token consume on the API path
GATED_EXTERNAL_ACTIONS: Final[frozenset[str]] = frozenset(
    {"external_submit", "send_funder_email"}
)

# Explicit denylist — workers must reject these task names / action keys
FORBIDDEN_AUTOMATED_PORTAL_ACTIONS: Final[frozenset[str]] = frozenset(
    {
        "portal_submit",
        "auto_submit_application",
        "scrape_and_submit",
        "bypass_captcha",
        "browser_submit",
    }
)


def discovery_live_enabled() -> bool:
    return os.getenv("GRANTPILOT_DISCOVERY_LIVE", "false").lower() in ("1", "true", "yes")


def scheduled_discovery_must_use_fixtures() -> bool:
    """Beat/CI default: fixtures only. Live scans require explicit env + non-fixture kwargs."""
    # When live is off, always fixtures.
    if not discovery_live_enabled():
        return True
    # Even if live is on, GRANTPILOT_DISCOVERY_SCHEDULE_FIXTURES=true forces fixtures for beat
    return os.getenv("GRANTPILOT_DISCOVERY_SCHEDULE_FIXTURES", "true").lower() in (
        "1",
        "true",
        "yes",
    )


def assert_not_automated_portal_action(action: str | None) -> None:
    key = (action or "").strip().lower()
    if key in FORBIDDEN_AUTOMATED_PORTAL_ACTIONS:
        raise PermissionError(
            f"Automated portal action '{key}' is forbidden. "
            "Founders record human-led submits after approval only."
        )


def external_action_requires_consumed_token(action: str) -> bool:
    return action in GATED_EXTERNAL_ACTIONS
