import os
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

IGNORED_FILESYSTEMS = frozenset(
    {
        "squashfs",
        "proc",
        "sysfs",
        "devtmpfs",
        "cgroup",
        "cgroup2",
    }
)


@dataclass(frozen=True, slots=True)
class MemoryMetrics:
    total_bytes: int
    available_bytes: int
    used_bytes: int
    percent: float


@dataclass(frozen=True, slots=True)
class DiskMetrics:
    device: str
    mountpoint: str
    filesystem: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    percent: float


@dataclass(frozen=True, slots=True)
class SystemMetrics:
    cpu_percent: float
    memory: MemoryMetrics
    disks: tuple[DiskMetrics, ...]
    uptime_seconds: float


def collect_system_metrics() -> SystemMetrics:
    """Collect CPU, memory, disk and uptime metrics from the local host."""
    memory = psutil.virtual_memory()

    disks = []
    seen_mountpoints = set()
    host_root_value = os.getenv("INFRAWATCH_HOST_ROOT")
    host_root = Path(host_root_value) if host_root_value else None

    for partition in psutil.disk_partitions(all=False):
        filesystem = partition.fstype.lower()

        if filesystem in IGNORED_FILESYSTEMS or partition.device.startswith(
            "/dev/loop"
        ):
            continue

        metric_mountpoint = partition.mountpoint

        if host_root is not None:
            try:
                relative_mountpoint = Path(partition.mountpoint).relative_to(
                    host_root
                )
            except ValueError:
                continue

            metric_mountpoint = (
                "/"
                if str(relative_mountpoint) == "."
                else f"/{relative_mountpoint.as_posix()}"
            )

        if metric_mountpoint in seen_mountpoints:
            continue

        seen_mountpoints.add(metric_mountpoint)

        try:
            usage = psutil.disk_usage(partition.mountpoint)
        except OSError:
            continue

        disks.append(
            DiskMetrics(
                device=partition.device,
                mountpoint=metric_mountpoint,
                filesystem=partition.fstype,
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
                percent=usage.percent,
            )
        )

    return SystemMetrics(
        cpu_percent=psutil.cpu_percent(interval=0.1),
        memory=MemoryMetrics(
            total_bytes=memory.total,
            available_bytes=memory.available,
            used_bytes=memory.used,
            percent=memory.percent,
        ),
        disks=tuple(disks),
        uptime_seconds=max(0.0, time.time() - psutil.boot_time()),
    )
