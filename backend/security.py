"""Security utilities: SSRF-safe URL validation, path-traversal guards, provider key auth, and rate limiting."""

from __future__ import annotations

import hmac
import ipaddress
import os
import re
import socket
import time
from collections import defaultdict, deque
from urllib.parse import urlparse


_SAFE_SDMX_TOKEN_RE = re.compile(r"^[A-Za-z0-9_@$.+\-()]+$")


class SecurityError(ValueError):
    """Raised when a caller supplies an unsafe URL, identifier, or invalid credential."""


def _allow_insecure_http() -> bool:
    return os.getenv("WORKBENCH_ALLOW_INSECURE_HTTP", "").strip().lower() in {
        "1",
        "true",
        "yes",
    }


def _is_forbidden_ip(ip_str: str, *, allow_loopback: bool = False) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if allow_loopback and ip.is_loopback:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _validate_public_url(
    raw_url: str,
    *,
    label: str,
    resolve_dns: bool = True,
    apply_sdmx_allowlist: bool = False,
    allow_local_http_loopback: bool = False,
) -> str:
    url = (raw_url or "").strip().rstrip("/")
    if not url:
        raise SecurityError(f"{label} is required.")
    if len(url) > 512:
        raise SecurityError(f"{label} is too long.")

    parsed = urlparse(url)
    allow_http = _allow_insecure_http()
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in allowed_schemes:
        raise SecurityError(f"{label} must use https://.")
    if parsed.username or parsed.password:
        raise SecurityError("Credentials embedded in URLs are not permitted.")
    if parsed.query or parsed.fragment:
        raise SecurityError(f"{label} must not contain query parameters or fragments.")

    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SecurityError(f"{label} must include a valid hostname.")

    permit_loopback = allow_local_http_loopback and allow_http
    is_local_host = (
        host in {"localhost", "localhost.localdomain"}
        or host.endswith(".local")
        or host.endswith(".internal")
    )
    if is_local_host and not (permit_loopback and host in {"localhost", "localhost.localdomain"}):
        raise SecurityError("Local and internal hostnames are not permitted.")

    if apply_sdmx_allowlist:
        allowed_hosts_raw = os.getenv("WORKBENCH_ALLOWED_HOSTS", "").strip()
        if allowed_hosts_raw:
            allowed_hosts = {h.strip().lower() for h in allowed_hosts_raw.split(",") if h.strip()}
            if host not in allowed_hosts:
                raise SecurityError(f"Host '{host}' is not in WORKBENCH_ALLOWED_HOSTS.")

    # Direct IP literal check
    parsed_ip = None
    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        parsed_ip = None
    if parsed_ip is not None and _is_forbidden_ip(str(parsed_ip), allow_loopback=permit_loopback):
        raise SecurityError("Private, loopback, or metadata IP addresses are not permitted.")

    if resolve_dns:
        default_port = 80 if parsed.scheme.lower() == "http" else 443
        try:
            infos = socket.getaddrinfo(host, parsed.port or default_port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise SecurityError(f"Could not resolve hostname '{host}': {exc}") from exc
        if not infos:
            raise SecurityError(f"Hostname '{host}' did not resolve to any address.")
        for info in infos:
            sockaddr = info[4]
            ip_str = sockaddr[0]
            if _is_forbidden_ip(ip_str, allow_loopback=permit_loopback):
                raise SecurityError(
                    f"Hostname '{host}' resolves to a restricted address and cannot be queried."
                )

    return url


def validate_sdmx_base_url(
    raw_url: str,
    *,
    resolve_dns: bool = True,
) -> str:
    """Validate an SDMX 2.1 REST base URL against SSRF and scheme abuse."""
    return _validate_public_url(
        raw_url,
        label="Target SDMX URL",
        resolve_dns=resolve_dns,
        apply_sdmx_allowlist=True,
        allow_local_http_loopback=False,
    )


def validate_llm_base_url(
    raw_url: str,
    *,
    resolve_dns: bool = True,
) -> str:
    """Validate a custom OpenAI-compatible LLM base URL against SSRF and scheme abuse.

    Always requires public HTTPS in production. Loopback HTTP (e.g. local Ollama) is permitted
    only when WORKBENCH_ALLOW_INSECURE_HTTP is explicitly enabled for local development.
    """
    return _validate_public_url(
        raw_url,
        label="LLM provider base URL",
        resolve_dns=resolve_dns,
        apply_sdmx_allowlist=False,
        allow_local_http_loopback=True,
    )


def validate_tool_arguments(tool_name: str, arguments: dict) -> None:
    """Reject path-traversal attempts in SDMX identifier arguments (defense in depth)."""
    if not isinstance(arguments, dict):
        return
    for key in ("flowRef", "hierarchyRef", "codelistRef", "agency"):
        val = arguments.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        cleaned = val.strip()
        if ".." in cleaned or "\\" in cleaned or "?" in cleaned or "#" in cleaned:
            raise SecurityError(f"Unsafe characters rejected in '{key}' for tool '{tool_name}'.")
        if key == "agency" and "/" in cleaned:
            raise SecurityError("Agency identifier must not contain '/'.")
        # For flowRef / hierarchyRef / codelistRef, validate each delimited segment
        segments = re.split(r"[,/:]", cleaned)
        for seg in segments:
            seg = seg.strip()
            if not seg:
                continue
            if seg in {".", ".."} or not _SAFE_SDMX_TOKEN_RE.match(seg):
                raise SecurityError(f"Invalid SDMX identifier segment '{seg}' in '{key}'.")


def resolve_provider_api_key(
    *,
    provider_id: str,
    provider_label: str,
    server_env_var: str,
    byok_key: str | None,
    access_code: str | None,
    allow_keyless: bool = False,
) -> tuple[str, str]:
    """Return `(api_key, auth_source)` where auth_source is `'byok'`, `'server'`, or `'keyless'`.

    Never logs or echoes the secret.
    """
    user_key = (byok_key or "").strip()
    min_len = 16 if provider_id == "anthropic" else 8
    if user_key:
        if len(user_key) < min_len or any(ch.isspace() for ch in user_key):
            raise SecurityError(f"The supplied {provider_label} API key format looks invalid.")
        return user_key, "byok"

    server_key = os.getenv(server_env_var, "").strip() if server_env_var else ""
    if server_key:
        required_code = os.getenv("WORKBENCH_ACCESS_CODE", "").strip()
        if required_code:
            supplied = (access_code or "").strip()
            if not supplied or not hmac.compare_digest(supplied, required_code):
                raise SecurityError(
                    f"Invalid or missing demo access passcode. Enter the shared passcode or supply your own {provider_label} API key."
                )
        return server_key, "server"

    if allow_keyless:
        return "", "keyless"

    raise SecurityError(
        f"A {provider_label} API key is required. Paste your key in Settings (kept in your browser session only)."
    )


def resolve_anthropic_api_key(
    *,
    byok_key: str | None,
    access_code: str | None,
) -> tuple[str, str]:
    """Backwards-compatible wrapper for Anthropic API key resolution."""
    return resolve_provider_api_key(
        provider_id="anthropic",
        provider_label="Anthropic",
        server_env_var="ANTHROPIC_API_KEY",
        byok_key=byok_key,
        access_code=access_code,
        allow_keyless=False,
    )


class SlidingWindowRateLimiter:
    """Lightweight in-memory per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
            return False, retry_after
        bucket.append(now)
        return True, 0
