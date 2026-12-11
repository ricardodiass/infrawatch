import asyncio
import ipaddress
import ssl
import time
from collections.abc import Callable
from datetime import datetime

import httpx

from app.core.settings import Settings
from app.schemas.probes import ProbeErrorKind, ProbeResult
from app.services.target_policy import (
    TargetPolicyError,
    ValidatedTarget,
    validate_target_url,
)
from app.workers.tls_certificate import inspect_tls_certificate


def _build_host_header(target: ValidatedTarget) -> str:
    """Build the Host header using the original authorized hostname."""
    try:
        ip = ipaddress.ip_address(target.hostname)
        hostname = f"[{ip.compressed}]" if ip.version == 6 else ip.compressed
    except ValueError:
        hostname = target.hostname

    default_port = 443 if target.scheme == "https" else 80

    if target.port != default_port:
        return f"{hostname}:{target.port}"

    return hostname


def _classify_error(exc: httpx.HTTPError) -> ProbeErrorKind:
    """Classify HTTPX errors without exposing sensitive exception details."""
    if isinstance(exc, httpx.TimeoutException):
        return ProbeErrorKind.TIMEOUT

    current: BaseException | None = exc

    while current is not None:
        if isinstance(current, ssl.SSLError):
            return ProbeErrorKind.TLS

        current = current.__cause__ or current.__context__

    if isinstance(exc, httpx.ConnectError):
        return ProbeErrorKind.CONNECTION

    return ProbeErrorKind.REQUEST


async def _collect_tls_certificate(
    target: ValidatedTarget,
    settings: Settings,
    inspector: Callable[[ValidatedTarget, float], datetime],
) -> tuple[bool, datetime | None]:
    """Collect the leaf certificate expiry without affecting the HTTP result."""
    try:
        expiry = await asyncio.to_thread(
            inspector,
            target,
            settings.monitor_timeout_seconds,
        )
    except Exception:
        return False, None

    return True, expiry


async def probe_http_service(
    url: str,
    settings: Settings,
    *,
    resolver: Callable | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    certificate_inspector: Callable[[ValidatedTarget, float], datetime] | None = None,
) -> ProbeResult:
    """Check one authorized HTTP/HTTPS service and inspect HTTPS expiry."""
    started_at = time.perf_counter()

    try:
        target = await asyncio.to_thread(
            validate_target_url,
            url,
            settings,
            resolver,
        )
    except TargetPolicyError:
        return ProbeResult(
            reachable=False,
            latency_ms=(time.perf_counter() - started_at) * 1000,
            error=ProbeErrorKind.POLICY,
        )

    certificate_task = None

    if target.scheme == "https":
        inspector = certificate_inspector or inspect_tls_certificate
        certificate_task = asyncio.create_task(
            _collect_tls_certificate(target, settings, inspector)
        )

    address = target.addresses[0]
    original_url = httpx.URL(url)
    pinned_url = original_url.copy_with(host=address)

    headers = {"Host": _build_host_header(target)}
    extensions = {"sni_hostname": target.hostname}

    client_transport = transport or httpx.AsyncHTTPTransport(
        verify=True,
        trust_env=False,
        retries=0,
    )

    reachable = False
    status_code = None
    error = None

    try:
        async with httpx.AsyncClient(
            transport=client_transport,
            timeout=settings.monitor_timeout_seconds,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            async with client.stream(
                "GET",
                pinned_url,
                headers=headers,
                extensions=extensions,
            ) as response:
                status_code = response.status_code
                reachable = True

    except httpx.HTTPError as exc:
        error = _classify_error(exc)

    latency_ms = (time.perf_counter() - started_at) * 1000

    certificate_check_success = None
    certificate_expiry = None

    if certificate_task is not None:
        certificate_check_success, certificate_expiry = await certificate_task

    return ProbeResult(
        reachable=reachable,
        status_code=status_code,
        latency_ms=latency_ms,
        error=error,
        tls_certificate_check_success=certificate_check_success,
        tls_certificate_expiry=certificate_expiry,
    )


def main() -> None:
    """Prevent accidental execution before worker integration."""
    raise SystemExit(
        "HTTP probe is a library component and must be called by a worker."
    )


if __name__ == "__main__":
    main()
