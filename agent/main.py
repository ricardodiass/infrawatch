import logging
import time
from threading import Event, Thread

from prometheus_client import CollectorRegistry

from agent.collectors.system import collect_system_metrics
from agent.dashboard import start_dashboard_server
from agent.http_monitor import HTTPMonitorScheduler, run_http_monitor_loop
from agent.prometheus import PrometheusExporter
from app.core.database import get_session_factory
from app.core.settings import get_settings

logger = logging.getLogger(__name__)


def run_agent() -> None:
    settings = get_settings()
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    exporter.update(collect_system_metrics())
    session_factory = get_session_factory()

    server, server_thread = start_dashboard_server(
        host=settings.metrics_host,
        port=settings.metrics_port,
        registry=registry,
        session_factory=session_factory,
        settings=settings,
    )

    stop_event = Event()

    scheduler = HTTPMonitorScheduler(
        session_factory=session_factory,
        exporter=exporter,
        settings=settings,
    )

    monitor_thread = Thread(
        target=run_http_monitor_loop,
        kwargs={
            "scheduler": scheduler,
            "stop_event": stop_event,
        },
        name="infrawatch-http-monitor",
        daemon=True,
    )

    logger.info(
        "InfraWatch Agent iniciado em http://%s:%s/",
        settings.metrics_host,
        settings.metrics_port,
    )
    logger.info(
        "Métricas Prometheus disponíveis em http://%s:%s/metrics",
        settings.metrics_host,
        settings.metrics_port,
    )

    try:
        monitor_thread.start()

        while True:
            time.sleep(settings.agent_collection_interval_seconds)
            exporter.update(collect_system_metrics())

    except KeyboardInterrupt:
        logger.info("Encerrando InfraWatch Agent...")

    finally:
        stop_event.set()
        monitor_thread.join(timeout=5)

        server.shutdown()
        server.server_close()
        server_thread.join(timeout=5)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    run_agent()


if __name__ == "__main__":
    main()
