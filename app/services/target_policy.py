import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit

from app.core.settings import Settings


class TargetPolicyError(ValueError):
    """Raised when a monitoring target violates the security policy."""


@dataclass(frozen=True, slots=True)
class ValidatedTarget:
    url: str
    scheme: str
    hostname: str
    port: int
    addresses: tuple[str, ...]


def normalize_hostname(hostname: str) -> str:
    """Normalize an IP address or DNS hostname."""
    if not hostname or "%" in hostname:
        raise TargetPolicyError("Invalid hostname.")

    try:
        return ipaddress.ip_address(hostname).compressed.lower()
    except ValueError:
        pass

    try:
        normalized = hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise TargetPolicyError("Invalid hostname.") from exc

    if len(normalized) > 253:
        raise TargetPolicyError("Invalid hostname.")

    labels = normalized.split(".")

    for label in labels:
        if (
            not label
            or len(label) > 63
            or re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
            is None
        ):
            raise TargetPolicyError("Invalid hostname.")

    return normalized


def get_allowed_hosts(settings: Settings) -> frozenset[str]:
    """Return the normalized list of explicitly authorized hosts."""
    entries = settings.monitor_allowed_hosts.split(",")

    allowed = set()

    for entry in entries:
        entry = entry.strip()

        if not entry:
            continue

        if "*" in entry:
            raise TargetPolicyError("Wildcard hosts are not supported.")

        allowed.add(normalize_hostname(entry))

    return frozenset(allowed)


def is_permitted_address(
    address: str,
    allow_private_networks: bool,
) -> bool:
    """Check whether an IP address is allowed by the network policy."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False

    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    if (
        ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_unspecified
        or ip.is_reserved
    ):
        return False

    if ip.is_global:
        return True

    return allow_private_networks and ip.is_private


def resolve_target_addresses(
    hostname: str,
    port: int,
    allow_private_networks: bool,
    resolver=None,
) -> tuple[str, ...]:
    """Resolve a hostname and validate every returned IP address."""
    resolve = resolver or socket.getaddrinfo

    try:
        results = resolve(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise TargetPolicyError("Unable to resolve target hostname.") from exc

    addresses = set()

    for result in results:
        address = result[4][0]

        if not is_permitted_address(address, allow_private_networks):
            raise TargetPolicyError(
                "Target resolves to a prohibited IP address."
            )

        addresses.add(ipaddress.ip_address(address).compressed)

    if not addresses:
        raise TargetPolicyError("Target hostname has no valid IP addresses.")

    return tuple(sorted(addresses))


def validate_target_url(
    url: str,
    settings: Settings,
    resolver=None,
) -> ValidatedTarget:
    """Validate a monitoring URL against the destination security policy."""
    if not isinstance(url, str) or not url or url != url.strip():
        raise TargetPolicyError("Invalid target URL.")

    if any(ord(char) <= 32 or ord(char) == 127 for char in url):
        raise TargetPolicyError("Target URL contains invalid characters.")

    try:
        parsed = urlsplit(url)
        scheme = parsed.scheme.lower()

        if scheme not in {"http", "https"}:
            raise TargetPolicyError("Only HTTP and HTTPS URLs are supported.")

        if parsed.username is not None or parsed.password is not None:
            raise TargetPolicyError("Credentials in URLs are not allowed.")

        if not parsed.hostname:
            raise TargetPolicyError("Target URL must contain a hostname.")

        hostname = normalize_hostname(parsed.hostname)
        port = parsed.port or (443 if scheme == "https" else 80)

    except ValueError as exc:
        if isinstance(exc, TargetPolicyError):
            raise
        raise TargetPolicyError("Malformed target URL.") from exc

    if hostname == "localhost" or hostname.endswith(
        (".localhost", ".local")
    ):
        raise TargetPolicyError("Local hostnames are not allowed.")

    allowed_hosts = get_allowed_hosts(settings)

    if hostname not in allowed_hosts:
        raise TargetPolicyError("Target hostname is not authorized.")

    try:
        ipaddress.ip_address(hostname)
        is_ip_address = True
    except ValueError:
        is_ip_address = False

    if is_ip_address:
        addresses = (hostname,)

        if not is_permitted_address(
            hostname,
            settings.monitor_allow_private_networks,
        ):
            raise TargetPolicyError("Target IP address is not permitted.")
    else:
        addresses = resolve_target_addresses(
            hostname=hostname,
            port=port,
            allow_private_networks=settings.monitor_allow_private_networks,
            resolver=resolver,
        )

    return ValidatedTarget(
        url=url,
        scheme=scheme,
        hostname=hostname,
        port=port,
        addresses=addresses,
    )
