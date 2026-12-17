"""Helpers for cookie-session authenticated API tests."""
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
) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "organisation_name": organisation_name,
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert "csrf_token" in data and data["csrf_token"]
    assert "access_token" not in data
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
    res = await client.post("/api/v1/auth/login", json=body)
    assert res.status_code == 200, res.text
    return res.json()
