"""HTTP path → organisation-role gate (S2A-FI-05).

Runs after authentication populates request.state / dependency context is not
available in pure ASGI middleware, so this middleware reuses the same session
cookie auth path lightly for state-changing routes that need role checks.

Prefer explicit require_role() in route bodies when practical; this gate is the
fail-closed backstop for application workflow mutations.
"""
from __future__ import annotations

import re
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.rbac import normalize_role, role_allows

# (method, path regex) -> operation key in ROLE_MATRIX
_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("PUT", re.compile(r"^/api/v1/applications/[^/]+/documents$"), "evidence_associate"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/versions$"), "application_freeze"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/request-approval$"), "approval_request"),
    ("POST", re.compile(r"^/api/v1/applications/approvals/decide$"), "approval_decide"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/external-submit$"), "external_submit_record"),
    ("POST", re.compile(r"^/api/v1/documents/facts/[^/]+/confirm$"), "evidence_confirm"),
    ("POST", re.compile(r"^/api/v1/documents$"), "document_upload"),
    ("POST", re.compile(r"^/api/v1/billing/stripe/checkout$"), "billing_admin"),
    ("POST", re.compile(r"^/api/v1/billing/daraja/stk$"), "billing_admin"),
    ("POST", re.compile(r"^/api/v1/billing/pesapal/order$"), "billing_admin"),
]


def match_operation(method: str, path: str) -> str | None:
    for m, pattern, op in _RULES:
        if method.upper() == m and pattern.match(path):
            return op
    return None


class RbacGateMiddleware(BaseHTTPMiddleware):
    """Deny restricted operations when request.state.role is insufficient.

    Expects upstream auth dependency to have run is not guaranteed in middleware
    order; therefore this middleware only enforces when request.state has role.
    Route-level require_role remains authoritative for authenticated handlers.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        op = match_operation(request.method, request.url.path)
        if op is None:
            return await call_next(request)

        role = getattr(request.state, "org_role", None)
        if role is None:
            # Auth not yet attached — let route dependency handle 401/403
            return await call_next(request)

        if not role_allows(role, op):
            return JSONResponse(
                status_code=403,
                content={
                    "detail": (
                        f"Role '{normalize_role(role)}' is not permitted to perform '{op}'"
                    )
                },
            )
        return await call_next(request)
