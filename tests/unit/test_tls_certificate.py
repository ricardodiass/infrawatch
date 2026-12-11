import ssl
from datetime import UTC, datetime, timedelta

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

import app.workers.tls_certificate as tls_certificate
from app.services.target_policy import ValidatedTarget


def make_certificate():
    private_key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC).replace(tzinfo=None)
    expiry = now + timedelta(days=45)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "api.example.com")])

    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(expiry)
        .sign(private_key, hashes.SHA256())
    )

    return certificate.public_bytes(
        serialization.Encoding.DER
    ), certificate.not_valid_after_utc


def test_inspector_uses_validated_ip_and_original_hostname_sni(monkeypatch):
    certificate_der, expected_expiry = make_certificate()
    received = {}

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeTLSConnection(FakeSocket):
        def getpeercert(self, *, binary_form):
            assert binary_form is True
            return certificate_der

    class FakeContext:
        def __init__(self):
            self.check_hostname = True
            self.verify_mode = ssl.CERT_REQUIRED

        def wrap_socket(self, connection, *, server_hostname):
            received["connection"] = connection
            received["server_hostname"] = server_hostname
            return FakeTLSConnection()

    fake_context = FakeContext()

    def create_connection(address, *, timeout):
        received["address"] = address
        received["timeout"] = timeout
        return FakeSocket()

    monkeypatch.setattr(
        tls_certificate.ssl,
        "create_default_context",
        lambda: fake_context,
    )
    monkeypatch.setattr(
        tls_certificate.socket,
        "create_connection",
        create_connection,
    )

    target = ValidatedTarget(
        url="https://api.example.com/health",
        scheme="https",
        hostname="api.example.com",
        port=443,
        addresses=("93.184.216.34",),
    )

    expiry = tls_certificate.inspect_tls_certificate(target, 3.5)

    assert expiry == expected_expiry
    assert received["address"] == ("93.184.216.34", 443)
    assert received["server_hostname"] == "api.example.com"
    assert received["timeout"] == 3.5
    assert fake_context.check_hostname is False
    assert fake_context.verify_mode == ssl.CERT_NONE


def test_inspector_rejects_non_https_targets():
    target = ValidatedTarget(
        url="http://api.example.com",
        scheme="http",
        hostname="api.example.com",
        port=80,
        addresses=("93.184.216.34",),
    )

    with pytest.raises(ValueError, match="HTTPS"):
        tls_certificate.inspect_tls_certificate(target, 1.0)


def test_inspector_fails_when_server_does_not_provide_a_certificate(monkeypatch):
    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeTLSConnection(FakeSocket):
        def getpeercert(self, *, binary_form):
            return None

    class FakeContext:
        def __init__(self):
            self.check_hostname = True
            self.verify_mode = ssl.CERT_REQUIRED

        def wrap_socket(self, connection, *, server_hostname):
            return FakeTLSConnection()

    monkeypatch.setattr(
        tls_certificate.ssl,
        "create_default_context",
        FakeContext,
    )
    monkeypatch.setattr(
        tls_certificate.socket,
        "create_connection",
        lambda *args, **kwargs: FakeSocket(),
    )

    target = ValidatedTarget(
        url="https://api.example.com",
        scheme="https",
        hostname="api.example.com",
        port=443,
        addresses=("93.184.216.34",),
    )

    with pytest.raises(ssl.SSLError, match="did not provide"):
        tls_certificate.inspect_tls_certificate(target, 1.0)
