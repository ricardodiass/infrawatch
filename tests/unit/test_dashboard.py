import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from prometheus_client import CollectorRegistry
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from agent.collectors.system import DiskMetrics, MemoryMetrics, SystemMetrics
from agent.dashboard import build_status_snapshot, start_dashboard_server
from agent.prometheus import PrometheusExporter
from app.core.database import Base
from app.core.settings import Settings
from app.models import MonitoredService
from app.schemas.probes import ProbeResult


def test_status_snapshot_translates_system_http_and_tls_metrics():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    exporter.update(
        SystemMetrics(
            cpu_percent=22.8,
            memory=MemoryMetrics(
                total_bytes=16_000,
                available_bytes=7_000,
                used_bytes=9_000,
                percent=56.25,
            ),
            disks=(
                DiskMetrics(
                    device="/dev/sda2",
                    mountpoint="/",
                    filesystem="ext4",
                    total_bytes=100_000,
                    used_bytes=20_000,
                    free_bytes=80_000,
                    percent=20.0,
                ),
            ),
            uptime_seconds=3600.0,
        )
    )
    checked_at = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
    expires_at = datetime(2027, 2, 22, 23, 53, tzinfo=UTC)
    exporter.update_http_probe(
        "1",
        ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=112.8,
            checked_at=checked_at,
            tls_certificate_check_success=True,
            tls_certificate_expiry=expires_at,
        ),
    )

    snapshot = build_status_snapshot(registry)

    assert snapshot["system"]["cpu_usage_percent"] == 22.8
    assert snapshot["system"]["memory"]["usage_percent"] == 56.25
    assert snapshot["system"]["memory"]["total_bytes"] == 16_000
    assert snapshot["system"]["uptime_seconds"] == 3600.0
    assert snapshot["disks"][0]["mountpoint"] == "/"
    assert snapshot["disks"][0]["usage_percent"] == 20.0
    assert snapshot["services"][0]["target"] == "1"
    assert snapshot["services"][0]["healthy"] is True
    assert snapshot["services"][0]["status_code"] == 200
    assert snapshot["services"][0]["latency_ms"] == 112.8
    assert snapshot["services"][0]["tls_check_success"] is True
    assert snapshot["services"][0]["tls_expiry_timestamp"] == expires_at.timestamp()


def test_status_snapshot_distinguishes_failed_tls_inspection():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    exporter.update_http_probe(
        "2",
        ProbeResult(
            reachable=False,
            status_code=None,
            latency_ms=500.0,
            tls_certificate_check_success=False,
        ),
    )

    service = build_status_snapshot(registry)["services"][0]

    assert service["healthy"] is False
    assert service["reachable"] is False
    assert service["tls_check_success"] is False
    assert "tls_expiry_timestamp" not in service


def test_status_snapshot_includes_active_and_paused_services():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    with session_factory() as db:
        db.add_all(
            [
                MonitoredService(
                    id=1,
                    name="Example Website",
                    url="https://example.com/",
                    is_active=False,
                    interval_seconds=60,
                ),
                MonitoredService(
                    id=2,
                    name="Portal ITI - Gov.br",
                    url="https://www.gov.br/iti/pt-br",
                    is_active=True,
                    interval_seconds=300,
                ),
            ]
        )
        db.commit()

    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    exporter.update_http_probe(
        "1",
        ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=80.0,
        ),
    )
    exporter.update_http_probe(
        "2",
        ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=125.0,
        ),
    )
    exporter.update_http_probe(
        "999",
        ProbeResult(
            reachable=True,
            status_code=200,
            latency_ms=50.0,
        ),
    )

    snapshot = build_status_snapshot(registry, session_factory)

    assert len(snapshot["services"]) == 2
    paused, active = snapshot["services"]

    assert paused["target"] == "1"
    assert paused["name"] == "Example Website"
    assert paused["is_active"] is False
    assert "healthy" not in paused

    assert active["target"] == "2"
    assert active["name"] == "Portal ITI - Gov.br"
    assert active["url"] == "https://www.gov.br/iti/pt-br"
    assert active["interval_seconds"] == 300
    assert active["is_active"] is True
    assert active["healthy"] is True

    engine.dispose()


def test_dashboard_proxies_service_management_without_exposing_api_key():
    class RecordingAPIHandler(BaseHTTPRequestHandler):
        def _respond(self, status_code):
            content_length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(content_length) if content_length else b""
            payload = json.loads(raw_body) if raw_body else None
            self.server.received_requests.append(
                {
                    "method": self.command,
                    "path": self.path,
                    "api_key": self.headers.get("X-API-Key"),
                    "payload": payload,
                }
            )

            if status_code == 204:
                response = b""
            else:
                response = json.dumps(
                    {"status": "ok", "method": self.command, "payload": payload}
                ).encode("utf-8")

            self.send_response(status_code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            if response:
                self.wfile.write(response)

        def do_POST(self):
            self._respond(201)

        def do_PATCH(self):
            self._respond(200)

        def do_DELETE(self):
            self._respond(204)

        def log_message(self, message, *args):
            return

    api_server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingAPIHandler)
    api_server.received_requests = []
    api_thread = Thread(target=api_server.serve_forever, daemon=True)
    api_thread.start()

    settings = Settings(
        _env_file=None,
        api_port=api_server.server_port,
        api_key=SecretStr("a" * 64),
    )
    dashboard, dashboard_thread = start_dashboard_server(
        host="127.0.0.1",
        port=0,
        registry=CollectorRegistry(),
        settings=settings,
    )
    dashboard_url = f"http://127.0.0.1:{dashboard.server_port}"
    payload = {
        "name": "Portal de teste",
        "url": "https://example.com",
        "is_active": True,
        "interval_seconds": 300,
    }

    try:
        create_request = Request(
            dashboard_url + "/api/services",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": dashboard_url,
            },
            method="POST",
        )

        with urlopen(create_request, timeout=2) as response:
            result = json.loads(response.read())
            assert response.status == 201
            assert result["method"] == "POST"

        update_payload = {"is_active": False}
        update_request = Request(
            dashboard_url + "/api/services/3",
            data=json.dumps(update_payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Origin": dashboard_url,
            },
            method="PATCH",
        )
        with urlopen(update_request, timeout=2) as response:
            result = json.loads(response.read())
            assert response.status == 200
            assert result["payload"] == update_payload

        delete_request = Request(
            dashboard_url + "/api/services/3",
            headers={"Origin": dashboard_url},
            method="DELETE",
        )
        with urlopen(delete_request, timeout=2) as response:
            assert response.status == 204
            assert response.read() == b""

        assert api_server.received_requests == [
            {
                "method": "POST",
                "path": "/services",
                "api_key": "a" * 64,
                "payload": payload,
            },
            {
                "method": "PATCH",
                "path": "/services/3",
                "api_key": "a" * 64,
                "payload": update_payload,
            },
            {
                "method": "DELETE",
                "path": "/services/3",
                "api_key": "a" * 64,
                "payload": None,
            },
        ]

        malicious_request = Request(
            dashboard_url + "/api/services/3",
            headers={
                "Origin": f"http://attacker.example:{dashboard.server_port}",
            },
            method="DELETE",
        )
        with pytest.raises(HTTPError) as error:
            urlopen(malicious_request, timeout=2)

        assert error.value.code == 403
        assert len(api_server.received_requests) == 3
    finally:
        dashboard.shutdown()
        dashboard.server_close()
        dashboard_thread.join(timeout=2)
        api_server.shutdown()
        api_server.server_close()
        api_thread.join(timeout=2)


def test_dashboard_serves_html_json_and_prometheus_metrics():
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)
    exporter.update(
        SystemMetrics(
            cpu_percent=10.0,
            memory=MemoryMetrics(
                total_bytes=1000,
                available_bytes=600,
                used_bytes=400,
                percent=40.0,
            ),
            disks=(),
            uptime_seconds=60.0,
        )
    )

    server, server_thread = start_dashboard_server(
        host="127.0.0.1",
        port=0,
        registry=registry,
    )
    base_url = f"http://127.0.0.1:{server.server_port}"

    try:
        with urlopen(base_url + "/", timeout=2) as response:
            page = response.read().decode("utf-8")
            assert response.status == 200
            assert "Visão geral da infraestrutura" in page
            assert 'id="service-form"' in page
            assert "Adicionar site para monitoramento" in page
            assert "Pausar" in page
            assert "Reativar" in page
            assert "Excluir" in page
            assert "service-action-message" in page

        with urlopen(base_url + "/api/status", timeout=2) as response:
            payload = json.loads(response.read())
            assert response.status == 200
            assert payload["system"]["cpu_usage_percent"] == 10.0

        with urlopen(base_url + "/metrics", timeout=2) as response:
            metrics = response.read().decode("utf-8")
            assert response.status == 200
            assert "infrawatch_cpu_usage_percent 10.0" in metrics
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2)
