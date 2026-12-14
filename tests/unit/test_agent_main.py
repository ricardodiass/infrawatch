from types import SimpleNamespace

from agent import main as agent_main


def test_run_agent_updates_metrics_and_shuts_down(monkeypatch):
    events = []
    metrics = object()
    registry = object()
    session_factory = object()
    scheduler_instance = object()
    monitor_threads = []

    server = SimpleNamespace(
        shutdown=lambda: events.append("shutdown"),
        server_close=lambda: events.append("server_close"),
    )

    server_thread = SimpleNamespace(
        join=lambda timeout: events.append(("server_join", timeout))
    )

    stop_event = SimpleNamespace(set=lambda: events.append("stop_event_set"))

    class FakeExporter:
        def __init__(self, received_registry):
            assert received_registry is registry

        def update(self, received_metrics):
            assert received_metrics is metrics
            events.append("update")

    class FakeScheduler:
        def __init__(self, session_factory, exporter, settings):
            assert session_factory is expected_session_factory
            assert settings is expected_settings
            assert isinstance(exporter, FakeExporter)
            events.append("scheduler_created")

    class FakeThread:
        def __init__(self, target, kwargs, name, daemon):
            assert target is agent_main.run_http_monitor_loop
            assert kwargs == {
                "scheduler": scheduler_instance,
                "stop_event": stop_event,
            }
            assert name == "infrawatch-http-monitor"
            assert daemon is True
            monitor_threads.append(self)

        def start(self):
            events.append("monitor_start")

        def join(self, timeout):
            events.append(("monitor_join", timeout))

    expected_settings = SimpleNamespace(
        metrics_port=9100,
        metrics_host="127.0.0.1",
        agent_collection_interval_seconds=15,
    )
    expected_session_factory = session_factory

    server_arguments = {}

    def fake_start_dashboard_server(**kwargs):
        server_arguments.update(kwargs)
        return server, server_thread

    sleep_count = 0

    def fake_sleep(seconds):
        nonlocal sleep_count
        sleep_count += 1

        assert seconds == 15

        if sleep_count == 2:
            raise KeyboardInterrupt

    def fake_scheduler(*args, **kwargs):
        FakeScheduler(*args, **kwargs)
        return scheduler_instance

    monkeypatch.setattr(agent_main, "get_settings", lambda: expected_settings)
    monkeypatch.setattr(agent_main, "get_session_factory", lambda: session_factory)
    monkeypatch.setattr(agent_main, "CollectorRegistry", lambda: registry)
    monkeypatch.setattr(agent_main, "PrometheusExporter", FakeExporter)
    monkeypatch.setattr(agent_main, "HTTPMonitorScheduler", fake_scheduler)
    monkeypatch.setattr(agent_main, "Event", lambda: stop_event)
    monkeypatch.setattr(agent_main, "Thread", FakeThread)
    monkeypatch.setattr(agent_main, "collect_system_metrics", lambda: metrics)
    monkeypatch.setattr(
        agent_main,
        "start_dashboard_server",
        fake_start_dashboard_server,
    )
    monkeypatch.setattr(agent_main.time, "sleep", fake_sleep)

    agent_main.run_agent()

    assert server_arguments == {
        "host": "127.0.0.1",
        "port": 9100,
        "registry": registry,
        "session_factory": session_factory,
        "settings": expected_settings,
    }
    assert len(monitor_threads) == 1
    assert events.count("update") == 2
    assert events.index("monitor_start") < events.index("stop_event_set")
    assert ("monitor_join", 5) in events
    assert "shutdown" in events
    assert "server_close" in events
    assert ("server_join", 5) in events
