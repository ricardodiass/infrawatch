from types import SimpleNamespace

from agent import main as agent_main


def test_run_agent_updates_metrics_and_shuts_down(monkeypatch):
    events = []
    metrics = object()
    registry = object()
    server = SimpleNamespace(
        shutdown=lambda: events.append("shutdown"),
        server_close=lambda: events.append("server_close"),
    )
    thread = SimpleNamespace(join=lambda timeout: events.append(("join", timeout)))

    class FakeExporter:
        def __init__(self, received_registry):
            assert received_registry is registry

        def update(self, received_metrics):
            assert received_metrics is metrics
            events.append("update")

    settings = SimpleNamespace(
        metrics_port=9100,
        metrics_host="127.0.0.1",
        agent_collection_interval_seconds=15,
    )

    server_arguments = {}

    def fake_start_http_server(**kwargs):
        server_arguments.update(kwargs)
        return server, thread

    sleep_count = 0

    def fake_sleep(seconds):
        nonlocal sleep_count
        sleep_count += 1

        if seconds != 15:
            raise AssertionError("Unexpected collection interval")

        if sleep_count == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(agent_main, "get_settings", lambda: settings)
    monkeypatch.setattr(agent_main, "CollectorRegistry", lambda: registry)
    monkeypatch.setattr(agent_main, "PrometheusExporter", FakeExporter)
    monkeypatch.setattr(agent_main, "collect_system_metrics", lambda: metrics)
    monkeypatch.setattr(agent_main, "start_http_server", fake_start_http_server)
    monkeypatch.setattr(agent_main.time, "sleep", fake_sleep)

    agent_main.run_agent()

    assert server_arguments == {
        "port": 9100,
        "addr": "127.0.0.1",
        "registry": registry,
    }
    assert events.count("update") == 2
    assert "shutdown" in events
    assert "server_close" in events
    assert ("join", 5) in events
