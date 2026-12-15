"""Allowlisted HTTP for discovery — SSRF-hardened, no CAPTCHA/MFA bypass.

Residual limitation (documented):
  The transport re-resolves DNS at request time and rejects private/reserved
  answers, but does not pin the TCP connection to the exact IP that was
  validated (httpx/anyio do not expose a stable cross-platform connect-to-IP
  with TLS SNI/hostname verification without a custom socket factory).
  Mitigation: strict allowlist + fail-closed DNS + redirect re-validation.
  Discovery remains restricted to allowlisted hosts.
"""
from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from app.discovery.allowlist import is_url_allowed, load_allowlist

USER_AGENT = "GrantPilotAI-Discovery/0.5 (+https://github.com/EngDee/codebase-migration-studio; research-bot)"
DEFAULT_TIMEOUT = 20.0
MAX_BODY_BYTES = 2_000_000
BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".lan",
)
METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata",
    "169.254.169.254",
    "metadata.azure.com",
    "metadata.packet.net",
}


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


def _is_blocked_ip(ip: str) -> bool:
    """True only when *ip* is a literal private/loopback/reserved address."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if addr.version == 4:
        # Explicit cloud metadata / link-local ranges
        if addr in ipaddress.ip_network("169.254.0.0/16"):
            return True
        if addr in ipaddress.ip_network("127.0.0.0/8"):
            return True
    if addr.version == 6:
        if addr in ipaddress.ip_network("::1/128"):
            return True
        if addr in ipaddress.ip_network("fe80::/10"):
            return True
        if addr in ipaddress.ip_network("fc00::/7"):
            return True
    return bool(
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def resolve_host_ips(hostname: str) -> list[str]:
    host = (hostname or "").lower().strip(".")
    if not host:
        return []
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return []
    ips: list[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in ips:
            ips.append(ip)
    return ips


def _host_resolves_to_blocked(hostname: str) -> bool:
    host = (hostname or "").lower().strip(".")
    if not host:
        return True
    if host in METADATA_HOSTS:
        return True
    if any(host.endswith(suf) for suf in BLOCKED_HOST_SUFFIXES):
        return True
    # Literal IP host
    if _is_blocked_ip(host):
        return True
    ips = resolve_host_ips(host)
    if not ips:
        return True  # fail closed on DNS failure
    # Any private/link-local answer → block (mixed public/private answers)
    return any(_is_blocked_ip(ip) for ip in ips)


def validate_public_https_url(url: str, *, check_dns: bool = True) -> str | None:
    """Return error code if URL is unsafe; None if OK."""
    try:
        parsed = urlparse(url)
    except Exception:  # noqa: BLE001
        return "malformed_url"
    if parsed.scheme not in ("https",):
        return "scheme_not_https"
    host = (parsed.hostname or "").lower()
    if not host:
        return "missing_host"
    if host in METADATA_HOSTS:
        return "metadata_host_blocked"
    if _is_blocked_ip(host):
        return "private_ip_blocked"
    if check_dns and _host_resolves_to_blocked(host):
        return "resolved_private_or_blocked"
    return None


class _SSRFProtectedTransport(httpx.AsyncHTTPTransport):
    """Re-validate destination at connection/request time (mitigate DNS rebinding).

    Does not pin TCP to a pre-resolved IP (see module docstring). Fail closed.
    """

    def __init__(self, *, skip_dns_check: bool = False, **kwargs):
        super().__init__(**kwargs)
        self._skip_dns_check = skip_dns_check

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self._skip_dns_check:
            err = validate_public_https_url(str(request.url), check_dns=True)
            if err:
                raise httpx.RequestError(f"ssrf_blocked:{err}", request=request)
        return await super().handle_async_request(request)


async def fetch_allowlisted_url(
    url: str,
    *,
    allowlist: list[dict] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    client: httpx.AsyncClient | None = None,
    method: str = "GET",
    json_body: dict | None = None,
    skip_dns_check: bool = False,
) -> FetchResult:
    """Allowlisted GET/POST. skip_dns_check is for unit tests with MockTransport only."""
    sources = allowlist if allowlist is not None else load_allowlist()
    if not is_url_allowed(url, sources):
        return FetchResult(
            url=url,
            status_code=0,
            content_type="",
            body="",
            error="url_not_allowlisted",
        )

    ssrf = validate_public_https_url(url, check_dns=not skip_dns_check)
    if ssrf:
        return FetchResult(url=url, status_code=0, content_type="", body="", error=ssrf)

    owns_client = client is None

    def _redirect_hook(request: httpx.Request) -> None:
        hop = str(request.url)
        if not is_url_allowed(hop, sources):
            raise httpx.RequestError(f"redirect_not_allowlisted:{hop}", request=request)
        err = validate_public_https_url(hop, check_dns=not skip_dns_check)
        if err:
            raise httpx.RequestError(f"redirect_ssrf:{err}:{hop}", request=request)

    client = client or httpx.AsyncClient(
        transport=_SSRFProtectedTransport(skip_dns_check=skip_dns_check),
        follow_redirects=True,
        timeout=timeout,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/json,*/*",
        },
        event_hooks={"request": [_redirect_hook]},
        max_redirects=5,
    )
    try:
        if method.upper() == "POST":
            resp = await client.post(url, json=json_body or {})
        else:
            resp = await client.get(url)

        final_url = str(resp.url)
        if not is_url_allowed(final_url, sources):
            return FetchResult(
                url=final_url,
                status_code=resp.status_code,
                content_type="",
                body="",
                error="final_url_not_allowlisted",
            )
        ferr = validate_public_https_url(final_url, check_dns=not skip_dns_check)
        if ferr:
            return FetchResult(
                url=final_url,
                status_code=resp.status_code,
                content_type="",
                body="",
                error=ferr,
            )

        ctype = (resp.headers.get("content-type") or "").split(";")[0].strip()
        raw = resp.content or b""
        if len(raw) > MAX_BODY_BYTES:
            return FetchResult(
                url=final_url,
                status_code=resp.status_code,
                content_type=ctype,
                body="",
                error="body_too_large",
            )
        text = raw.decode("utf-8", errors="replace")
        return FetchResult(
            url=final_url,
            status_code=resp.status_code,
            content_type=ctype,
            body=text,
            error=None if resp.is_success else f"http_{resp.status_code}",
        )
    except httpx.TimeoutException:
        return FetchResult(url=url, status_code=0, content_type="", body="", error="timeout")
    except httpx.HTTPError as exc:
        return FetchResult(
            url=url, status_code=0, content_type="", body="", error=f"http_error:{exc}"
        )
    finally:
        if owns_client:
            await client.aclose()
