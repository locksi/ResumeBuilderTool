"""Outbound HTTP for untrusted URLs, with SSRF protection."""

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

USER_AGENT = "CareerPilot/0.1 (job search assistant)"
MAX_BYTES = 8 * 1024 * 1024


class UnsafeURL(ValueError):
    pass


def check_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeURL("Only http(s) URLs are allowed")
    if parsed.username or parsed.password:
        raise UnsafeURL("Credentials in URLs are not allowed")
    if parsed.port not in (None, 80, 443):
        raise UnsafeURL("Only ports 80 and 443 are allowed")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise UnsafeURL("Host could not be resolved") from exc
    for info in infos:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise UnsafeURL("URL resolves to a non-public address")
    return url


def safe_get(url: str, *, timeout: float = 20.0, max_redirects: int = 4, max_bytes: int = MAX_BYTES) -> httpx.Response:
    """GET with every redirect hop validated and a response size cap.

    Residual risk: DNS rebinding between the check and the connection; documented in docs/THREAT_MODEL.md.
    """
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        for _ in range(max_redirects + 1):
            check_public_url(url)
            with client.stream("GET", url) as response:
                if response.is_redirect:
                    url = urljoin(url, response.headers.get("location", ""))
                    continue
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > max_bytes:
                        raise UnsafeURL("Response too large")
                headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-encoding", "content-length")}
                return httpx.Response(response.status_code, headers=headers, content=bytes(body), request=response.request)
    raise UnsafeURL("Too many redirects")
