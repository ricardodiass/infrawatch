from datetime import UTC, datetime

import pytest
from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.parser import text_string_to_metric_families

from agent.prometheus import PrometheusExporter
from app.schemas.probes import ProbeErrorKind, ProbeResult


def get_samples(registry):
    output = generate_latest(registry).decode("utf-8")
    return [
        sample
        for family in text_string_to_metric_families(output)
        for sample in family.samples
    ]


def get_value(samples, metric_name, target):
    sample = next(
        sample
        for sample in samples
        if sample.name == metric_name and sample.labels.get("target") == target
    )
    return sample.value


def test_exporter_publishes_healthy_http_probe():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    checked_at = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)

    result = ProbeResult(
        reachable=True,
        status_code=200,
        latency_ms=125.0,
        checked_at=checked_at,
    )

    exporter.update_http_probe("public-api", result)
    samples = get_samples(registry)

    assert get_value(samples, "infrawatch_http_probe_up", "public-api") == 1
    assert get_value(samples, "infrawatch_http_probe_reachable", "public-api") == 1
    assert get_value(samples, "infrawatch_http_probe_status_code", "public-api") == 200
    assert (
        get_value(samples, "infrawatch_http_probe_latency_seconds", "public-api")
        == 0.125
    )
    assert (
        get_value(
            samples,
            "infrawatch_http_probe_last_check_timestamp_seconds",
            "public-api",
        )
        == checked_at.timestamp()
    )


def test_http_error_is_reachable_but_unhealthy():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    result = ProbeResult(
        reachable=True,
        status_code=503,
        latency_ms=80.0,
    )

    exporter.update_http_probe("public-api", result)
    samples = get_samples(registry)

    assert get_value(samples, "infrawatch_http_probe_up", "public-api") == 0
    assert get_value(samples, "infrawatch_http_probe_reachable", "public-api") == 1
    assert get_value(samples, "infrawatch_http_probe_status_code", "public-api") == 503


def test_unreachable_service_publishes_zero_status():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    result = ProbeResult(
        reachable=False,
        status_code=None,
        latency_ms=1000.0,
        error=ProbeErrorKind.TIMEOUT,
    )

    exporter.update_http_probe("public-api", result)
    samples = get_samples(registry)

    assert get_value(samples, "infrawatch_http_probe_up", "public-api") == 0
    assert get_value(samples, "infrawatch_http_probe_reachable", "public-api") == 0
    assert get_value(samples, "infrawatch_http_probe_status_code", "public-api") == 0


def test_updating_one_target_preserves_other_targets():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    exporter.update_http_probe(
        "public-api",
        ProbeResult(reachable=True, status_code=200, latency_ms=50.0),
    )
    exporter.update_http_probe(
        "internal-api",
        ProbeResult(reachable=False, status_code=None, latency_ms=500.0),
    )

    samples = get_samples(registry)

    assert get_value(samples, "infrawatch_http_probe_up", "public-api") == 1
    assert get_value(samples, "infrawatch_http_probe_up", "internal-api") == 0


@pytest.mark.parametrize("target", ["", " ", " public-api"])
def test_exporter_rejects_invalid_target_identifier(target):
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    result = ProbeResult(
        reachable=True,
        status_code=200,
        latency_ms=50.0,
    )

    with pytest.raises(ValueError):
        exporter.update_http_probe(target, result)


def test_remove_http_probe_preserves_other_targets():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    result = ProbeResult(
        reachable=True,
        status_code=200,
        latency_ms=50.0,
    )

    exporter.update_http_probe("1", result)
    exporter.update_http_probe("2", result)

    exporter.remove_http_probe("1")

    samples = get_samples(registry)

    assert not any(sample.labels.get("target") == "1" for sample in samples)
    assert any(sample.labels.get("target") == "2" for sample in samples)
