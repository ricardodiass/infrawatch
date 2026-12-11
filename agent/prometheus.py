from prometheus_client import CollectorRegistry, Gauge

from agent.collectors.system import SystemMetrics
from app.schemas.probes import ProbeResult


class PrometheusExporter:
    """Expose system and HTTP probe metrics through Prometheus."""

    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        registry = registry if registry is not None else CollectorRegistry()

        self.cpu_usage = Gauge(
            "infrawatch_cpu_usage_percent",
            "CPU utilization percentage.",
            registry=registry,
        )

        self.memory_total = Gauge(
            "infrawatch_memory_total_bytes",
            "Total physical memory in bytes.",
            registry=registry,
        )

        self.memory_available = Gauge(
            "infrawatch_memory_available_bytes",
            "Available physical memory in bytes.",
            registry=registry,
        )

        self.memory_used = Gauge(
            "infrawatch_memory_used_bytes",
            "Used physical memory in bytes.",
            registry=registry,
        )

        self.memory_usage = Gauge(
            "infrawatch_memory_usage_percent",
            "Memory utilization percentage.",
            registry=registry,
        )

        disk_labels = ["device", "mountpoint", "filesystem"]

        self.disk_total = Gauge(
            "infrawatch_disk_total_bytes",
            "Total disk capacity in bytes.",
            disk_labels,
            registry=registry,
        )

        self.disk_used = Gauge(
            "infrawatch_disk_used_bytes",
            "Used disk capacity in bytes.",
            disk_labels,
            registry=registry,
        )

        self.disk_free = Gauge(
            "infrawatch_disk_free_bytes",
            "Free disk capacity in bytes.",
            disk_labels,
            registry=registry,
        )

        self.disk_usage = Gauge(
            "infrawatch_disk_usage_percent",
            "Disk utilization percentage.",
            disk_labels,
            registry=registry,
        )

        self.uptime = Gauge(
            "infrawatch_uptime_seconds",
            "System uptime in seconds.",
            registry=registry,
        )

        probe_labels = ["target"]

        self.http_probe_up = Gauge(
            "infrawatch_http_probe_up",
            "Whether the HTTP service is healthy (1) or unhealthy (0).",
            probe_labels,
            registry=registry,
        )

        self.http_probe_reachable = Gauge(
            "infrawatch_http_probe_reachable",
            "Whether the HTTP service returned an HTTP response.",
            probe_labels,
            registry=registry,
        )

        self.http_probe_status_code = Gauge(
            "infrawatch_http_probe_status_code",
            "Last HTTP response status code, or 0 if no response was received.",
            probe_labels,
            registry=registry,
        )

        self.http_probe_latency = Gauge(
            "infrawatch_http_probe_latency_seconds",
            "HTTP probe latency in seconds.",
            probe_labels,
            registry=registry,
        )

        self.http_probe_last_check = Gauge(
            "infrawatch_http_probe_last_check_timestamp_seconds",
            "Unix timestamp of the last HTTP probe.",
            probe_labels,
            registry=registry,
        )

    def update(self, metrics: SystemMetrics) -> None:
        """Update Prometheus metrics with the latest system measurements."""
        self.cpu_usage.set(metrics.cpu_percent)

        self.memory_total.set(metrics.memory.total_bytes)
        self.memory_available.set(metrics.memory.available_bytes)
        self.memory_used.set(metrics.memory.used_bytes)
        self.memory_usage.set(metrics.memory.percent)

        self.disk_total.clear()
        self.disk_used.clear()
        self.disk_free.clear()
        self.disk_usage.clear()

        for disk in metrics.disks:
            labels = {
                "device": disk.device,
                "mountpoint": disk.mountpoint,
                "filesystem": disk.filesystem,
            }

            self.disk_total.labels(**labels).set(disk.total_bytes)
            self.disk_used.labels(**labels).set(disk.used_bytes)
            self.disk_free.labels(**labels).set(disk.free_bytes)
            self.disk_usage.labels(**labels).set(disk.percent)

        self.uptime.set(metrics.uptime_seconds)

    def update_http_probe(self, target: str, result: ProbeResult) -> None:
        """Publish one HTTP probe result using a non-sensitive target identifier."""
        if not target or target != target.strip():
            raise ValueError("Target identifier must be non-empty and trimmed.")

        labels = {"target": target}

        self.http_probe_up.labels(**labels).set(int(result.healthy))
        self.http_probe_reachable.labels(**labels).set(int(result.reachable))
        self.http_probe_status_code.labels(**labels).set(result.status_code or 0)
        self.http_probe_latency.labels(**labels).set(result.latency_ms / 1000)
        self.http_probe_last_check.labels(**labels).set(result.checked_at.timestamp())

    def remove_http_probe(self, target: str) -> None:
        """Remove all HTTP probe metrics associated with one target."""
        self.http_probe_up.remove(target)
        self.http_probe_reachable.remove(target)
        self.http_probe_status_code.remove(target)
        self.http_probe_latency.remove(target)
        self.http_probe_last_check.remove(target)
