from datetime import UTC

import pytest
from pydantic import ValidationError

from app.schemas.probes import ProbeErrorKind, ProbeResult


def test_successful_response_is_healthy():
    result = ProbeResult(
        reachable=True,
        status_code=200,
        latency_ms=45.5,
    )

    assert result.healthy is True
    assert result.error is None
    assert result.status_code == 200
    assert result.checked_at.tzinfo == UTC


@pytest.mark.parametrize("status_code", [201, 204, 301, 302, 399])
def test_success_and_redirect_statuses_are_healthy(status_code):
    result = ProbeResult(
        reachable=True,
        status_code=status_code,
        latency_ms=20.0,
    )

    assert result.healthy is True


def test_server_error_is_reachable_but_unhealthy():
    result = ProbeResult(
        reachable=True,
        status_code=500,
        latency_ms=80.0,
    )

    assert result.reachable is True
    assert result.healthy is False


def test_failed_connection_is_not_healthy():
    result = ProbeResult(
        reachable=False,
        latency_ms=100.0,
        error=ProbeErrorKind.CONNECTION,
    )

    assert result.healthy is False
    assert result.status_code is None


def test_probe_result_rejects_negative_latency():
    with pytest.raises(ValidationError):
        ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=-1.0,
        )


def test_probe_result_is_immutable():
    result = ProbeResult(
        reachable=True,
        status_code=200,
        latency_ms=10.0,
    )

    with pytest.raises(ValidationError):
        result.reachable = False
