"""HTTP path → organisation-role mapping (S2A-FI-05).

Authoritative enforcement is in deps.get_current_context via require_role after
session authentication. match_operation returns None for unmatched paths so
unknown routes never receive elevated permissions by accident.

Middleware remains a non-authoritative backstop only when request.state.org_role
is already present; it must not be treated as the security boundary.
"""
from __future__ import annotations

import re
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.rbac import normalize_role, role_allows

# (method, path regex) -> operation key in ROLE_MATRIX
# Paths use [^/]+ so empty segments never match.
_RULES: list[tuple[str, re.Pattern[str], str]] = [
    ("PUT", re.compile(r"^/api/v1/applications/[^/]+/documents$"), "evidence_associate"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/versions$"), "application_freeze"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/request-approval$"), "approval_request"),
    ("POST", re.compile(r"^/api/v1/applications/approvals/decide$"), "approval_decide"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/external-submit$"), "external_submit_record"),
    ("POST", re.compile(r"^/api/v1/applications/[^/]+/run-draft$"), "draft_edit"),
    ("PUT", re.compile(r"^/api/v1/applications/[^/]+/draft$"), "draft_edit"),
    ("POST", re.compile(r"^/api/v1/documents/facts/[^/]+/confirm$"), "evidence_confirm"),
    ("POST", re.compile(r"^/api/v1/documents$"), "document_upload"),
    ("POST", re.compile(r"^/api/v1/billing/stripe/checkout$"), "billing_admin"),
    ("POST", re.compile(r"^/api/v1/billing/daraja/stk$"), "billing_admin"),
    ("POST", re.compile(r"^/api/v1/billing/pesapal/order$"), "billing_admin"),
]


def match_operation(method: str, path: str) -> str | None:
    """Return ROLE_MATRIX operation for an exact method+path, else None."""
    if not method or not path:
        return None
    # Strip query string if a full URL path+query is ever passed
    path_only = path.split("?", 1)[0]
    for m, pattern, op in _RULES:
        if method.upper() == m and pattern.match(path_only):
            return op
    return None


class RbacGateMiddleware(BaseHTTPMiddleware):
    """Non-authoritative backstop when request.state.org_role is already set.

    Route dependency require_role remains the security boundary.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        op = match_operation(request.method, request.url.path)
        if op is None:
            return await call_next(request)

        role = getattr(request.state, "org_role", None)
        if role is None:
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
