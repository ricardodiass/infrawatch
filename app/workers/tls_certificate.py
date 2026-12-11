import socket
import ssl
from datetime import datetime

from cryptography import x509

from app.services.target_policy import ValidatedTarget


def inspect_tls_certificate(
    target: ValidatedTarget,
    timeout_seconds: float,
) -> datetime:
    """Read the leaf certificate expiry from an already validated HTTPS target.

    This metadata-only handshake does not send application data. The normal
    HTTP probe independently validates the certificate chain and hostname.
    """
    if target.scheme != "https":
        raise ValueError("TLS certificate inspection requires an HTTPS target.")

    address = target.addresses[0]
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE

    with socket.create_connection(
        (address, target.port),
        timeout=timeout_seconds,
    ) as connection:
        with context.wrap_socket(
            connection,
            server_hostname=target.hostname,
        ) as tls_connection:
            certificate_der = tls_connection.getpeercert(binary_form=True)

    if not certificate_der:
        raise ssl.SSLError("The remote server did not provide a TLS certificate.")

    certificate = x509.load_der_x509_certificate(certificate_der)
    return certificate.not_valid_after_utc
