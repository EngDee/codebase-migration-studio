"""Allowlisted HTTP GET for discovery — no CAPTCHA/MFA bypass."""
from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.discovery.allowlist import is_url_allowed, load_allowlist

USER_AGENT = "GrantPilotAI-Discovery/0.5 (+https://github.com/EngDee/codebase-migration-studio; research-bot)"
DEFAULT_TIMEOUT = 20.0


@dataclass
class FetchResult:
    url: str
    status_code: int
    content_type: str
    body: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and 200 <= self.status_code < 300 and bool(self.body)


async def fetch_allowlisted_url(
    url: str,
    *,
    allowlist: list[dict] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    client: httpx.AsyncClient | None = None,
) -> FetchResult:
    sources = allowlist if allowlist is not None else load_allowlist()
    if not is_url_allowed(url, sources):
        return FetchResult(
            url=url,
            status_code=0,
            content_type="",
            body="",
            error="url_not_allowlisted",
        )

    owns_client = client is None
    client = client or httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json,*/*"},
    )
    try:
        resp = await client.get(url)
        ctype = (resp.headers.get("content-type") or "").split(";")[0].strip()
        # Cap body size to avoid memory blowups
        text = resp.text[:2_000_000]
        return FetchResult(
            url=str(resp.url),
            status_code=resp.status_code,
            content_type=ctype,
            body=text,
            error=None if resp.is_success else f"http_{resp.status_code}",
        )
    except httpx.TimeoutException:
        return FetchResult(url=url, status_code=0, content_type="", body="", error="timeout")
    except httpx.HTTPError as exc:
        return FetchResult(url=url, status_code=0, content_type="", body="", error=f"http_error:{exc}")
    finally:
        if owns_client:
            await client.aclose()
