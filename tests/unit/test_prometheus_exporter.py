from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.parser import text_string_to_metric_families

from agent.collectors.system import DiskMetrics, MemoryMetrics, SystemMetrics
from agent.prometheus import PrometheusExporter


def build_metrics(disks=()):
    return SystemMetrics(
        cpu_percent=25.5,
        memory=MemoryMetrics(
            total_bytes=16000,
            available_bytes=6000,
            used_bytes=10000,
            percent=62.5,
        ),
        disks=tuple(disks),
        uptime_seconds=3600.0,
    )


def get_samples(registry):
    output = generate_latest(registry).decode("utf-8")

    return [
        sample
        for family in text_string_to_metric_families(output)
        for sample in family.samples
    ]


def test_exporter_exposes_system_metrics():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    disk = DiskMetrics(
        device="/dev/sda1",
        mountpoint="/",
        filesystem="ext4",
        total_bytes=100000,
        used_bytes=40000,
        free_bytes=60000,
        percent=40.0,
    )

    exporter.update(build_metrics(disks=(disk,)))
    samples = get_samples(registry)

    values = {sample.name: sample.value for sample in samples}

    assert values["infrawatch_cpu_usage_percent"] == 25.5
    assert values["infrawatch_memory_total_bytes"] == 16000
    assert values["infrawatch_memory_available_bytes"] == 6000
    assert values["infrawatch_memory_used_bytes"] == 10000
    assert values["infrawatch_memory_usage_percent"] == 62.5
    assert values["infrawatch_uptime_seconds"] == 3600.0

    disk_sample = next(
        sample for sample in samples if sample.name == "infrawatch_disk_usage_percent"
    )

    assert disk_sample.value == 40.0
    assert disk_sample.labels["mountpoint"] == "/"
    assert disk_sample.labels["filesystem"] == "ext4"


def test_exporter_removes_stale_disk_metrics():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    disk = DiskMetrics(
        device="/dev/sda1",
        mountpoint="/",
        filesystem="ext4",
        total_bytes=100000,
        used_bytes=40000,
        free_bytes=60000,
        percent=40.0,
    )

    exporter.update(build_metrics(disks=(disk,)))
    exporter.update(build_metrics())

    samples = get_samples(registry)

    assert not any(sample.name == "infrawatch_disk_total_bytes" for sample in samples)
