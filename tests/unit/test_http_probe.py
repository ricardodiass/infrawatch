import asyncio
import socket
from datetime import UTC, datetime

import httpx

from app.core.settings import Settings
from app.schemas.probes import ProbeErrorKind
from app.workers.http_probe import probe_http_service


def make_settings():
    return Settings(
        _env_file=None,
        monitor_allowed_hosts="api.example.com",
        monitor_allow_private_networks=False,
        monitor_timeout_seconds=1.0,
    )


def make_resolver(address="93.184.216.34"):
    def resolver(hostname, port, type):
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                (address, port),
            )
        ]

    return resolver


def make_certificate_inspector(expiry=None):
    captured = {}

    def inspect(target, timeout):
        captured["hostname"] = target.hostname
        captured["address"] = target.addresses[0]
        captured["timeout"] = timeout
        return expiry or datetime(2030, 1, 1, tzinfo=UTC)

    return inspect, captured


def test_successful_probe_pins_ip_preserves_hostname_and_inspects_certificate():
    received = {}

    async def handler(request):
        received["url"] = request.url
        received["host"] = request.headers["host"]
        received["sni"] = request.extensions["sni_hostname"]
        return httpx.Response(200, request=request)

    inspector, inspected = make_certificate_inspector()

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com/health",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=inspector,
        )
    )

    assert result.reachable is True
    assert result.healthy is True
    assert result.status_code == 200
    assert result.latency_ms >= 0
    assert result.tls_certificate_check_success is True
    assert result.tls_certificate_expiry == datetime(2030, 1, 1, tzinfo=UTC)

    assert received["url"].host == "93.184.216.34"
    assert received["host"] == "api.example.com"
    assert received["sni"] == "api.example.com"
    assert inspected == {
        "hostname": "api.example.com",
        "address": "93.184.216.34",
        "timeout": 1.0,
    }


def test_server_error_is_reachable_but_unhealthy():
    async def handler(request):
        return httpx.Response(503, request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=make_certificate_inspector()[0],
        )
    )

    assert result.reachable is True
    assert result.healthy is False
    assert result.status_code == 503
    assert result.tls_certificate_check_success is True


def test_redirect_is_not_followed():
    requests = []

    async def handler(request):
        requests.append(request)
        return httpx.Response(
            302,
            headers={"Location": "http://127.0.0.1/admin"},
            request=request,
        )

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=make_certificate_inspector()[0],
        )
    )

    assert result.status_code == 302
    assert result.reachable is True
    assert len(requests) == 1


def test_unauthorized_target_is_rejected_without_request():
    def forbidden_request(request):
        raise AssertionError("HTTP request must not be performed")

    def forbidden_dns(*args, **kwargs):
        raise AssertionError("DNS must not be queried")

    def forbidden_inspection(*args, **kwargs):
        raise AssertionError("Certificate must not be inspected")

    result = asyncio.run(
        probe_http_service(
            "https://other.example.com",
            make_settings(),
            resolver=forbidden_dns,
            transport=httpx.MockTransport(forbidden_request),
            certificate_inspector=forbidden_inspection,
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.POLICY
    assert result.tls_certificate_check_success is None


def test_timeout_is_classified():
    async def handler(request):
        raise httpx.ReadTimeout("Request timed out", request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=make_certificate_inspector()[0],
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.TIMEOUT
    assert result.tls_certificate_check_success is True


def test_connection_error_is_classified():
    async def handler(request):
        raise httpx.ConnectError("Connection failed", request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=make_certificate_inspector()[0],
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.CONNECTION
    assert result.tls_certificate_check_success is True


def test_certificate_inspection_failure_does_not_change_http_result():
    async def handler(request):
        return httpx.Response(200, request=request)

    def failing_inspector(target, timeout):
        raise OSError("Certificate inspection failed")

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=failing_inspector,
        )
    )

    assert result.reachable is True
    assert result.healthy is True
    assert result.tls_certificate_check_success is False
    assert result.tls_certificate_expiry is None


def test_http_service_does_not_create_tls_certificate_metrics():
    async def handler(request):
        return httpx.Response(200, request=request)

    settings = Settings(
        _env_file=None,
        monitor_allowed_hosts="api.example.com",
        monitor_timeout_seconds=1.0,
    )

    def forbidden_inspection(*args, **kwargs):
        raise AssertionError("HTTP service must not inspect a TLS certificate")

    result = asyncio.run(
        probe_http_service(
            "http://api.example.com/health",
            settings,
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
            certificate_inspector=forbidden_inspection,
        )
    )

    assert result.healthy is True
    assert result.tls_certificate_check_success is None
    assert result.tls_certificate_expiry is None
