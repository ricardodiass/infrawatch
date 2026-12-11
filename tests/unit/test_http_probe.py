import asyncio
import socket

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


def test_successful_probe_pins_ip_and_preserves_hostname():
    received = {}

    async def handler(request):
        received["url"] = request.url
        received["host"] = request.headers["host"]
        received["sni"] = request.extensions["sni_hostname"]
        return httpx.Response(200, request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com/health",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
        )
    )

    assert result.reachable is True
    assert result.healthy is True
    assert result.status_code == 200
    assert result.latency_ms >= 0

    assert received["url"].host == "93.184.216.34"
    assert received["host"] == "api.example.com"
    assert received["sni"] == "api.example.com"


def test_server_error_is_reachable_but_unhealthy():
    async def handler(request):
        return httpx.Response(503, request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
        )
    )

    assert result.reachable is True
    assert result.healthy is False
    assert result.status_code == 503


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

    result = asyncio.run(
        probe_http_service(
            "https://other.example.com",
            make_settings(),
            resolver=forbidden_dns,
            transport=httpx.MockTransport(forbidden_request),
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.POLICY


def test_timeout_is_classified():
    async def handler(request):
        raise httpx.ReadTimeout("Request timed out", request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.TIMEOUT


def test_connection_error_is_classified():
    async def handler(request):
        raise httpx.ConnectError("Connection failed", request=request)

    result = asyncio.run(
        probe_http_service(
            "https://api.example.com",
            make_settings(),
            resolver=make_resolver(),
            transport=httpx.MockTransport(handler),
        )
    )

    assert result.reachable is False
    assert result.error == ProbeErrorKind.CONNECTION
