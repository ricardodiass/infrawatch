from types import SimpleNamespace

from agent.collectors import system


def test_collect_system_metrics_returns_host_metrics(monkeypatch):
    memory = SimpleNamespace(
        total=8192,
        available=4096,
        used=4096,
        percent=50.0,
    )
    disk = SimpleNamespace(
        total=1000,
        used=400,
        free=600,
        percent=40.0,
    )
    partition = SimpleNamespace(
        device="/dev/sda1",
        mountpoint="/",
        fstype="ext4",
    )

    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval: 12.5)
    monkeypatch.setattr(system.psutil, "virtual_memory", lambda: memory)
    monkeypatch.setattr(system.psutil, "disk_partitions", lambda all: [partition])
    monkeypatch.setattr(system.psutil, "disk_usage", lambda path: disk)
    monkeypatch.setattr(system.psutil, "boot_time", lambda: 900.0)
    monkeypatch.setattr(system.time, "time", lambda: 1000.0)

    metrics = system.collect_system_metrics()

    assert metrics.cpu_percent == 12.5
    assert metrics.memory.total_bytes == 8192
    assert metrics.memory.available_bytes == 4096
    assert metrics.memory.used_bytes == 4096
    assert metrics.memory.percent == 50.0

    assert len(metrics.disks) == 1
    assert metrics.disks[0].mountpoint == "/"
    assert metrics.disks[0].total_bytes == 1000
    assert metrics.disks[0].percent == 40.0

    assert metrics.uptime_seconds == 100.0


def test_collect_system_metrics_skips_inaccessible_disks(monkeypatch):
    partition = SimpleNamespace(
        device="/dev/sda1",
        mountpoint="/mnt/restricted",
        fstype="ext4",
    )

    memory = SimpleNamespace(
        total=8192,
        available=4096,
        used=4096,
        percent=50.0,
    )

    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval: 0.0)
    monkeypatch.setattr(system.psutil, "virtual_memory", lambda: memory)
    monkeypatch.setattr(system.psutil, "disk_partitions", lambda all: [partition])

    def disk_usage(path):
        raise OSError("Permission denied")

    monkeypatch.setattr(system.psutil, "disk_usage", disk_usage)
    monkeypatch.setattr(system.psutil, "boot_time", lambda: 900.0)
    monkeypatch.setattr(system.time, "time", lambda: 1000.0)

    metrics = system.collect_system_metrics()

    assert metrics.disks == ()
    assert metrics.uptime_seconds == 100.0


def test_collect_system_metrics_ignores_snap_disks(monkeypatch):
    partitions = [
        SimpleNamespace(
            device="/dev/loop0",
            mountpoint="/snap/core/1",
            fstype="squashfs",
        ),
        SimpleNamespace(
            device="/dev/sda2",
            mountpoint="/",
            fstype="ext4",
        ),
    ]

    memory = SimpleNamespace(
        total=8192,
        available=4096,
        used=4096,
        percent=50.0,
    )

    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval: 10.0)
    monkeypatch.setattr(system.psutil, "virtual_memory", lambda: memory)
    monkeypatch.setattr(system.psutil, "disk_partitions", lambda all: partitions)
    monkeypatch.setattr(
        system.psutil,
        "disk_usage",
        lambda path: SimpleNamespace(
            total=1000,
            used=400,
            free=600,
            percent=40.0,
        ),
    )
    monkeypatch.setattr(system.psutil, "boot_time", lambda: 900.0)
    monkeypatch.setattr(system.time, "time", lambda: 1000.0)

    metrics = system.collect_system_metrics()

    assert len(metrics.disks) == 1
    assert metrics.disks[0].device == "/dev/sda2"
    assert metrics.disks[0].mountpoint == "/"



def test_collect_system_metrics_uses_host_mounts_when_configured(monkeypatch):
    partitions = [
        SimpleNamespace(
            device="overlay",
            mountpoint="/",
            fstype="overlay",
        ),
        SimpleNamespace(
            device="/dev/sda1",
            mountpoint="/host",
            fstype="ext4",
        ),
        SimpleNamespace(
            device="/dev/sda2",
            mountpoint="/host/boot",
            fstype="ext4",
        ),
        SimpleNamespace(
            device="/dev/sdb1",
            mountpoint="/mnt/external",
            fstype="ext4",
        ),
    ]
    memory = SimpleNamespace(
        total=8192,
        available=4096,
        used=4096,
        percent=50.0,
    )
    disk = SimpleNamespace(
        total=1000,
        used=400,
        free=600,
        percent=40.0,
    )
    accessed_paths = []

    monkeypatch.setenv("INFRAWATCH_HOST_ROOT", "/host")
    monkeypatch.setattr(system.psutil, "cpu_percent", lambda interval: 10.0)
    monkeypatch.setattr(system.psutil, "virtual_memory", lambda: memory)
    monkeypatch.setattr(system.psutil, "disk_partitions", lambda all: partitions)
    monkeypatch.setattr(
        system.psutil,
        "disk_usage",
        lambda path: accessed_paths.append(path) or disk,
    )
    monkeypatch.setattr(system.psutil, "boot_time", lambda: 900.0)
    monkeypatch.setattr(system.time, "time", lambda: 1000.0)

    metrics = system.collect_system_metrics()

    assert [item.mountpoint for item in metrics.disks] == ["/", "/boot"]
    assert accessed_paths == ["/host", "/host/boot"]
