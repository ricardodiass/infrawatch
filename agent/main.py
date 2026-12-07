import logging
import time

from prometheus_client import CollectorRegistry, start_http_server

from agent.collectors.system import collect_system_metrics
from agent.prometheus import PrometheusExporter
from app.core.settings import get_settings

logger = logging.getLogger(__name__)


def run_agent() -> None:
    settings = get_settings()
    registry = CollectorRegistry()
    exporter = PrometheusExporter(registry)

    exporter.update(collect_system_metrics())

    server, thread = start_http_server(
        port=settings.metrics_port,
        addr=settings.metrics_host,
        registry=registry,
    )

    logger.info(
        "InfraWatch Agent iniciado em http://%s:%s/metrics",
        settings.metrics_host,
        settings.metrics_port,
    )

    try:
        while True:
            time.sleep(settings.agent_collection_interval_seconds)
            exporter.update(collect_system_metrics())
    except KeyboardInterrupt:
        logger.info("Encerrando InfraWatch Agent...")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    run_agent()


if __name__ == "__main__":
    main()
