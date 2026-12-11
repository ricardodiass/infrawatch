import socket

import pytest

from app.core.settings import Settings
from app.services.target_policy import (
    TargetPolicyError,
    get_allowed_hosts,
    is_permitted_address,
    validate_target_url,
)


def make_settings(
    allowed_hosts="api.example.com",
    allow_private=False,
):
    return Settings(
        _env_file=None,
        monitor_allowed_hosts=allowed_hosts,
        monitor_allow_private_networks=allow_private,
    )


def make_dns_result(address, port):
    family = socket.AF_INET6 if ":" in address else socket.AF_INET

    if family == socket.AF_INET6:
        sockaddr = (address, port, 0, 0)
    else:
        sockaddr = (address, port)

    return [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", sockaddr)]


def test_validates_authorized_https_target():
    settings = make_settings()

    def resolver(hostname, port, type):
        return make_dns_result("93.184.216.34", port)

    target = validate_target_url(
        "https://api.example.com/health",
        settings,
        resolver=resolver,
    )

    assert target.scheme == "https"
    assert target.hostname == "api.example.com"
    assert target.port == 443
    assert target.addresses == ("93.184.216.34",)


def test_rejects_unauthorized_host_without_dns_lookup():
    settings = make_settings()

    def resolver(*args, **kwargs):
        raise AssertionError("DNS must not be queried")

    with pytest.raises(TargetPolicyError, match="not authorized"):
        validate_target_url(
            "https://other.example.com",
            settings,
            resolver=resolver,
        )


@pytest.mark.parametrize(
    "url",
    [
        "ftp://api.example.com",
        "file:///etc/passwd",
        "https://user:password@api.example.com",
        "https://api.example.com:invalid",
        "https://bad..example.com",
    ],
)
def test_rejects_invalid_target_urls(url):
    with pytest.raises(TargetPolicyError):
        validate_target_url(url, make_settings())


def test_rejects_wildcard_hosts():
    settings = make_settings("*.example.com")

    with pytest.raises(TargetPolicyError, match="Wildcard"):
        get_allowed_hosts(settings)


def test_blocks_private_dns_addresses_by_default():
    settings = make_settings()

    def resolver(hostname, port, type):
        return make_dns_result("192.168.1.10", port)

    with pytest.raises(TargetPolicyError, match="prohibited"):
        validate_target_url(
            "https://api.example.com",
            settings,
            resolver=resolver,
        )


def test_allows_explicitly_authorized_private_dns_addresses():
    settings = make_settings(allow_private=True)

    def resolver(hostname, port, type):
        return make_dns_result("192.168.1.10", port)

    target = validate_target_url(
        "https://api.example.com",
        settings,
        resolver=resolver,
    )

    assert target.addresses == ("192.168.1.10",)


def test_rejects_mixed_public_and_loopback_dns_addresses():
    settings = make_settings()

    def resolver(hostname, port, type):
        return make_dns_result("93.184.216.34", port) + make_dns_result(
            "127.0.0.1", port
        )

    with pytest.raises(TargetPolicyError, match="prohibited"):
        validate_target_url(
            "https://api.example.com",
            settings,
            resolver=resolver,
        )


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "::1",
        "169.254.1.10",
        "224.0.0.1",
        "0.0.0.0",
    ],
)
def test_blocks_special_ip_addresses_even_when_private_networks_are_enabled(
    address,
):
    assert not is_permitted_address(address, allow_private_networks=True)


def test_rejects_localhost_even_when_authorized():
    settings = make_settings("localhost", allow_private=True)

    with pytest.raises(TargetPolicyError, match="Local hostnames"):
        validate_target_url("http://localhost", settings)
