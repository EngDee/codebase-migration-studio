"""Helpers for cookie-session authenticated API tests.

Browser auth is opaque HttpOnly sessions + CSRF. Tests must:
- rely on the client's cookie jar after register/login
- send X-CSRF-Token + trusted Origin on state-changing requests
- use separate AsyncClient instances for separate organisations
"""
from __future__ import annotations

from httpx import AsyncClient

TRUSTED_ORIGIN = "http://localhost:5173"


def csrf_headers(csrf: str, origin: str = TRUSTED_ORIGIN) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Origin": origin}


async def register_session(
    client: AsyncClient,
    *,
    email: str,
    password: str = "password123",
    organisation_name: str = "Test Org",
    full_name: str | None = None,
) -> dict:
    body: dict = {
        "email": email,
        "password": password,
        "organisation_name": organisation_name,
    }
    if full_name is not None:
        body["full_name"] = full_name
    res = await client.post(
        "/api/v1/auth/register",
        json=body,
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data.get("csrf_token"), "csrf_token required in session response"
    assert "access_token" not in data, "browser JWT must not be returned"
    return data


async def login_session(
    client: AsyncClient,
    *,
    email: str,
    password: str = "password123",
    organisation_id: str | None = None,
) -> dict:
    body: dict = {"email": email, "password": password}
    if organisation_id:
        body["organisation_id"] = organisation_id
    res = await client.post(
        "/api/v1/auth/login",
        json=body,
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    if data.get("status") == "organisation_selection_required":
        return data
    assert data.get("csrf_token"), data
    return data


async def auth_headers_for(
    client: AsyncClient,
    *,
    email: str,
    password: str = "password123",
    organisation_name: str = "Test Org",
) -> dict[str, str]:
    """Register and return CSRF/Origin headers (session cookie stays on client)."""
    data = await register_session(
        client, email=email, password=password, organisation_name=organisation_name
    )
    return csrf_headers(data["csrf_token"])


async def logout_session(client: AsyncClient, csrf: str) -> None:
    res = await client.post("/api/v1/auth/logout", headers=csrf_headers(csrf))
    assert res.status_code == 200, res.text
