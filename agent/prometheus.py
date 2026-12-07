from prometheus_client import CollectorRegistry, Gauge

from agent.collectors.system import SystemMetrics


class PrometheusExporter:
    """Expose system metrics through a Prometheus registry."""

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
