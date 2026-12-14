from __future__ import annotations

import json
import logging
import socket
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, generate_latest
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.settings import Settings
from app.models import MonitoredService

logger = logging.getLogger(__name__)
DASHBOARD_FILE = Path(__file__).with_name("dashboard.html")
SessionFactory = Callable[[], Session]


def _load_service_metadata(
    session_factory: SessionFactory | None,
) -> dict[str, dict[str, Any]] | None:
    """Load display metadata for active and paused services.

    Return None when database metadata is unavailable so metric-only fallback
    remains possible; an empty mapping means the database has no services.
    """
    if session_factory is None:
        return None

    try:
        with session_factory() as db:
            services = db.scalars(
                select(MonitoredService).order_by(MonitoredService.id)
            ).all()

        return {
            str(service.id): {
                "name": service.name,
                "url": service.url,
                "interval_seconds": service.interval_seconds,
                "is_active": service.is_active,
            }
            for service in services
        }
    except SQLAlchemyError:
        logger.exception("Unable to load monitored service metadata for dashboard.")
        return None


def build_status_snapshot(
    registry: CollectorRegistry,
    session_factory: SessionFactory | None = None,
) -> dict[str, Any]:
    """Translate exporter samples and service metadata into a status snapshot."""
    samples: dict[str, list[Any]] = {}

    for family in registry.collect():
        for sample in family.samples:
            samples.setdefault(sample.name, []).append(sample)

    def first_value(name: str) -> float | None:
        rows = samples.get(name, [])
        return float(rows[0].value) if rows else None

    def rows(name: str) -> list[Any]:
        return samples.get(name, [])

    memory = {
        "total_bytes": first_value("infrawatch_memory_total_bytes"),
        "used_bytes": first_value("infrawatch_memory_used_bytes"),
        "available_bytes": first_value("infrawatch_memory_available_bytes"),
        "usage_percent": first_value("infrawatch_memory_usage_percent"),
    }

    disks_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    disk_metrics = {
        "infrawatch_disk_total_bytes": "total_bytes",
        "infrawatch_disk_used_bytes": "used_bytes",
        "infrawatch_disk_free_bytes": "free_bytes",
        "infrawatch_disk_usage_percent": "usage_percent",
    }

    for metric_name, field in disk_metrics.items():
        for sample in rows(metric_name):
            labels = sample.labels
            key = (
                labels.get("device", ""),
                labels.get("mountpoint", ""),
                labels.get("filesystem", ""),
            )
            disk = disks_by_key.setdefault(
                key,
                {
                    "device": key[0],
                    "mountpoint": key[1],
                    "filesystem": key[2],
                },
            )
            disk[field] = float(sample.value)

    service_metadata = _load_service_metadata(session_factory)
    services_by_target: dict[str, dict[str, Any]] = {
        target: {"target": target, **metadata}
        for target, metadata in (service_metadata or {}).items()
    }
    service_metrics = {
        "infrawatch_http_probe_up": "healthy",
        "infrawatch_http_probe_reachable": "reachable",
        "infrawatch_http_probe_status_code": "status_code",
        "infrawatch_http_probe_latency_seconds": "latency_ms",
        "infrawatch_http_probe_last_check_timestamp_seconds": "last_check_timestamp",
        "infrawatch_tls_certificate_check_success": "tls_check_success",
        "infrawatch_tls_certificate_expiry_timestamp_seconds": "tls_expiry_timestamp",
    }

    for metric_name, field in service_metrics.items():
        for sample in rows(metric_name):
            target = sample.labels.get("target", "unknown")
            if service_metadata is not None and target not in services_by_target:
                continue
            service = services_by_target.setdefault(target, {"target": target})
            if service.get("is_active") is False:
                continue
            value = float(sample.value)

            if field in {"healthy", "reachable", "tls_check_success"}:
                service[field] = bool(value)
            elif field == "latency_ms":
                service[field] = round(value * 1000, 2)
            elif field == "status_code":
                service[field] = int(value)
            else:
                service[field] = value

    return {
        "hostname": socket.gethostname(),
        "updated_at": datetime.now(UTC).isoformat(),
        "system": {
            "cpu_usage_percent": first_value("infrawatch_cpu_usage_percent"),
            "memory": memory,
            "uptime_seconds": first_value("infrawatch_uptime_seconds"),
        },
        "disks": sorted(
            disks_by_key.values(),
            key=lambda item: (item["mountpoint"], item["device"]),
        ),
        "services": sorted(
            services_by_target.values(),
            key=lambda item: item["target"],
        ),
    }


class DashboardRequestHandler(BaseHTTPRequestHandler):
    """Serve the human dashboard and keep the Prometheus endpoint compatible."""

    registry: CollectorRegistry
    dashboard_html: bytes
    session_factory: SessionFactory | None = None
    settings: Settings | None = None
    protocol_version = "HTTP/1.1"
    server_version = "InfraWatch"
    sys_version = ""

    def do_GET(self) -> None:
        path = urlsplit(self.path).path

        if path == "/":
            self._send(200, self.dashboard_html, "text/html; charset=utf-8")
            return

        if path == "/api/status":
            payload = json.dumps(
                build_status_snapshot(self.registry, self.session_factory),
                ensure_ascii=False,
                allow_nan=False,
            ).encode()
            self._send(200, payload, "application/json; charset=utf-8")
            return

        if path == "/metrics":
            self._send(200, generate_latest(self.registry), CONTENT_TYPE_LATEST)
            return

        if path == "/healthz":
            self._send(
                200,
                b'{"status":"ok"}',
                "application/json; charset=utf-8",
            )
            return

        self._send(
            404,
            b'{"detail":"Not found"}',
            "application/json; charset=utf-8",
        )

    def do_POST(self) -> None:
        self._proxy_service_request("POST")

    def do_PATCH(self) -> None:
        self._proxy_service_request("PATCH")

    def do_DELETE(self) -> None:
        self._proxy_service_request("DELETE")

    def _proxy_service_request(self, method: str) -> None:
        """Forward local service management requests to the authenticated API."""
        path = urlsplit(self.path).path
        has_body = method in {"POST", "PATCH"}

        if method == "POST" and path == "/api/services":
            api_path = "/services"
        elif method in {"PATCH", "DELETE"}:
            parts = path.split("/")
            if (
                len(parts) != 4
                or parts[:3] != ["", "api", "services"]
                or not parts[3].isdigit()
                or int(parts[3]) < 1
            ):
                self._send(
                    404,
                    b'{"detail":"Not found"}',
                    "application/json; charset=utf-8",
                )
                return
            api_path = f"/services/{int(parts[3])}"
        else:
            self._send(
                404,
                b'{"detail":"Not found"}',
                "application/json; charset=utf-8",
            )
            return

        if not self._is_local_same_origin_request():
            self._send(
                403,
                '{"detail":"Solicitação local não autorizada."}'.encode(),
                "application/json; charset=utf-8",
            )
            return

        if self.settings is None:
            self._send(
                503,
                '{"detail":"Configuração da API indisponível."}'.encode(),
                "application/json; charset=utf-8",
            )
            return

        api_key = self.settings.api_key.get_secret_value()
        if not api_key:
            self._send(
                503,
                '{"detail":"API Key não configurada no .env."}'.encode(),
                "application/json; charset=utf-8",
            )
            return

        body = None
        if has_body:
            try:
                content_length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                content_length = 0

            if content_length < 1:
                self._send(
                    400,
                    '{"detail":"Corpo da requisição vazio ou inválido."}'.encode(),
                    "application/json; charset=utf-8",
                )
                return

            if content_length > 16_384:
                self._send(
                    413,
                    '{"detail":"Requisição muito grande."}'.encode(),
                    "application/json; charset=utf-8",
                )
                return

            body = self.rfile.read(content_length)
            try:
                payload = json.loads(body)
            except (json.JSONDecodeError, UnicodeDecodeError):
                payload = None

            if not isinstance(payload, dict):
                self._send(
                    400,
                    '{"detail":"Envie os dados do serviço em formato JSON."}'.encode(),
                    "application/json; charset=utf-8",
                )
                return

        api_headers = {"X-API-Key": api_key}
        if body is not None:
            api_headers["Content-Type"] = "application/json"

        api_request = Request(
            url=f"http://127.0.0.1:{self.settings.api_port}{api_path}",
            data=body,
            headers=api_headers,
            method=method,
        )

        try:
            with urlopen(api_request, timeout=8) as response:
                self._send(
                    response.status,
                    response.read(),
                    response.headers.get(
                        "Content-Type",
                        "application/json; charset=utf-8",
                    ),
                )
        except HTTPError as exc:
            self._send(
                exc.code,
                exc.read(),
                exc.headers.get("Content-Type", "application/json; charset=utf-8"),
            )
        except OSError:
            logger.warning("Dashboard could not reach the local FastAPI service.")
            self._send(
                503,
                (
                    '{"detail":"API indisponível. Inicie a API FastAPI '
                    'na porta configurada e tente novamente."}'
                ).encode(),
                "application/json; charset=utf-8",
            )

    def _is_local_same_origin_request(self) -> bool:
        """Reject cross-origin requests to this loopback-only dashboard."""
        origin = self.headers.get("Origin", "")
        host = self.headers.get("Host", "")

        if not origin or not host:
            return False

        try:
            parsed_origin = urlsplit(origin)
            origin_port = parsed_origin.port
        except ValueError:
            return False

        return (
            parsed_origin.scheme == "http"
            and parsed_origin.hostname in {"127.0.0.1", "localhost"}
            and origin_port == self.server.server_port
            and host.lower() == parsed_origin.netloc.lower()
        )

    def _send(self, status_code: int, body: bytes, content_type: str) -> None:
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

        if content_type.startswith("text/html"):
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; "
                "script-src 'unsafe-inline'; connect-src 'self'; "
                "img-src 'self' data:",
            )

        self.end_headers()
        self.wfile.write(body)

    def log_message(self, message: str, *args: Any) -> None:
        logger.debug("Dashboard HTTP: " + message, *args)


class DashboardHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def start_dashboard_server(
    host: str,
    port: int,
    registry: CollectorRegistry,
    session_factory: SessionFactory | None = None,
    settings: Settings | None = None,
) -> tuple[DashboardHTTPServer, Thread]:
    """Start the dashboard and Prometheus endpoints on the same local port."""
    dashboard_html = DASHBOARD_FILE.read_bytes()
    handler = type(
        "BoundDashboardRequestHandler",
        (DashboardRequestHandler,),
        {
            "registry": registry,
            "dashboard_html": dashboard_html,
            "session_factory": session_factory,
            "settings": settings,
        },
    )
    server = DashboardHTTPServer((host, port), handler)
    server_thread = Thread(
        target=server.serve_forever,
        name="infrawatch-dashboard-http",
        daemon=True,
    )
    server_thread.start()
    return server, server_thread
