import pytest
from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.parser import text_string_to_metric_families
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from agent.http_monitor import HTTPMonitorScheduler, run_http_monitor_loop
from agent.prometheus import PrometheusExporter
from app.core.database import Base
from app.core.settings import Settings
from app.models import MonitoredService
from app.schemas.probes import ProbeResult


@pytest.fixture
def database():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    factory = sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )

    yield factory

    engine.dispose()


@pytest.fixture
def exporter():
    registry = CollectorRegistry()
    return PrometheusExporter(registry), registry


def add_service(database, name, interval=60):
    with database() as db:
        service = MonitoredService(
            name=name,
            url=f"https://{name}.example.com",
            interval_seconds=interval,
        )
        db.add(service)
        db.commit()
        db.refresh(service)
        return service.id


def metric_value(registry, metric_name, target):
    output = generate_latest(registry).decode("utf-8")
    samples = [
        sample
        for family in text_string_to_metric_families(output)
        for sample in family.samples
    ]

    return next(
        sample.value
        for sample in samples
        if sample.name == metric_name and sample.labels.get("target") == str(target)
    )


def metric_exists(registry, target):
    output = generate_latest(registry).decode("utf-8")

    return any(
        sample.labels.get("target") == str(target)
        for family in text_string_to_metric_families(output)
        for sample in family.samples
    )


def make_probe(calls):
    async def probe(url, settings):
        calls.append(url)
        return ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=50.0,
        )

    return probe


def make_settings():
    return Settings(_env_file=None)


def test_scheduler_runs_new_service_immediately(database, exporter):
    prometheus, registry = exporter
    service_id = add_service(database, "public-api")
    calls = []

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe(calls),
        clock=lambda: 100.0,
    )

    scheduler.run_once()

    assert len(calls) == 1
    assert (
        metric_value(
            registry,
            "infrawatch_http_probe_up",
            service_id,
        )
        == 1
    )


def test_scheduler_respects_individual_interval(database, exporter):
    prometheus, _ = exporter
    add_service(database, "public-api", interval=10)
    calls = []
    current_time = [100.0]

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe(calls),
        clock=lambda: current_time[0],
    )

    scheduler.run_once()
    assert len(calls) == 1

    current_time[0] = 109.0
    scheduler.run_once()
    assert len(calls) == 1

    current_time[0] = 110.0
    scheduler.run_once()
    assert len(calls) == 2


def test_services_use_independent_intervals(database, exporter):
    prometheus, _ = exporter
    add_service(database, "fast-api", interval=5)
    add_service(database, "slow-api", interval=20)
    calls = []

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe(calls),
        clock=lambda: current_time[0],
    )

    current_time = [100.0]
    scheduler.run_once()
    assert len(calls) == 2

    current_time[0] = 105.0
    scheduler.run_once()
    assert len(calls) == 3

    current_time[0] = 120.0
    scheduler.run_once()
    assert len(calls) == 5


def test_configuration_change_triggers_immediate_probe(database, exporter):
    prometheus, _ = exporter
    service_id = add_service(database, "public-api", interval=60)
    calls = []

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe(calls),
        clock=lambda: 100.0,
    )

    scheduler.run_once()
    assert len(calls) == 1

    with database() as db:
        service = db.get(MonitoredService, service_id)
        service.interval_seconds = 30
        db.commit()

    scheduler.run_once()
    assert len(calls) == 2


def test_deactivated_service_metrics_are_removed(database, exporter):
    prometheus, registry = exporter
    service_id = add_service(database, "public-api")
    calls = []

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe(calls),
        clock=lambda: 100.0,
    )

    scheduler.run_once()
    assert metric_exists(registry, service_id)

    with database() as db:
        service = db.get(MonitoredService, service_id)
        service.is_active = False
        db.commit()

    scheduler.run_once()

    assert not metric_exists(registry, service_id)


def test_deleted_service_metrics_are_removed(database, exporter):
    prometheus, registry = exporter
    service_id = add_service(database, "public-api")

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=make_probe([]),
        clock=lambda: 100.0,
    )

    scheduler.run_once()
    assert metric_exists(registry, service_id)

    with database() as db:
        service = db.get(MonitoredService, service_id)
        db.delete(service)
        db.commit()

    scheduler.run_once()

    assert not metric_exists(registry, service_id)


def test_probe_failure_marks_service_unhealthy(database, exporter):
    prometheus, registry = exporter
    service_id = add_service(database, "public-api")

    async def failing_probe(url, settings):
        raise RuntimeError("Simulated failure")

    scheduler = HTTPMonitorScheduler(
        database,
        prometheus,
        make_settings(),
        probe=failing_probe,
        clock=lambda: 100.0,
    )

    scheduler.run_once()

    assert (
        metric_value(
            registry,
            "infrawatch_http_probe_up",
            service_id,
        )
        == 0
    )


def test_scheduler_rejects_invalid_concurrency(database, exporter):
    prometheus, _ = exporter

    with pytest.raises(ValueError):
        HTTPMonitorScheduler(
            database,
            prometheus,
            make_settings(),
            max_concurrency=0,
        )


def test_monitor_loop_runs_and_stops():
    class FakeScheduler:
        runs = 0

        def run_once(self):
            self.runs += 1

    class FakeStopEvent:
        stopped = False
        timeouts = []

        def is_set(self):
            return self.stopped

        def wait(self, timeout):
            self.timeouts.append(timeout)
            self.stopped = True

    scheduler = FakeScheduler()
    event = FakeStopEvent()

    run_http_monitor_loop(scheduler, event, tick_seconds=0.5)

    assert scheduler.runs == 1
    assert event.timeouts == [0.5]


def test_monitor_loop_survives_scheduler_failure():
    class FakeScheduler:
        def run_once(self):
            raise RuntimeError("Simulated failure")

    class FakeStopEvent:
        stopped = False

        def is_set(self):
            return self.stopped

        def wait(self, timeout):
            self.stopped = True

    event = FakeStopEvent()

    run_http_monitor_loop(FakeScheduler(), event)

    assert event.stopped is True


def test_monitor_loop_rejects_invalid_tick_interval():
    with pytest.raises(ValueError):
        run_http_monitor_loop(
            scheduler=None,
            stop_event=None,
            tick_seconds=0,
        )
