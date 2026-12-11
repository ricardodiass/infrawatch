import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agent.prometheus import PrometheusExporter
from app.core.settings import Settings
from app.models import MonitoredService
from app.schemas.probes import ProbeErrorKind, ProbeResult
from app.workers.http_probe import probe_http_service

logger = logging.getLogger(__name__)

MAX_CONCURRENT_HTTP_PROBES = 20

SessionFactory = Callable[[], Session]
ProbeFunction = Callable[[str, Settings], Awaitable[ProbeResult]]


@dataclass(frozen=True)
class ServiceTarget:
    id: int
    url: str
    interval_seconds: int


class HTTPMonitorScheduler:
    """Schedule HTTP probes using each service's configured interval."""

    def __init__(
        self,
        session_factory: SessionFactory,
        exporter: PrometheusExporter,
        settings: Settings,
        *,
        probe: ProbeFunction = probe_http_service,
        clock: Callable[[], float] = time.monotonic,
        max_concurrency: int = MAX_CONCURRENT_HTTP_PROBES,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be positive.")

        self._session_factory = session_factory
        self._exporter = exporter
        self._settings = settings
        self._probe = probe
        self._clock = clock
        self._max_concurrency = max_concurrency

        self._next_checks: dict[int, float] = {}
        self._configurations: dict[int, tuple[str, int]] = {}
        self._known_targets: set[int] = set()

    def run_once(self) -> None:
        """Load active services, execute due probes and clean stale metrics."""
        now = self._clock()

        try:
            with self._session_factory() as db:
                services = db.scalars(
                    select(MonitoredService)
                    .where(MonitoredService.is_active.is_(True))
                    .order_by(MonitoredService.id)
                ).all()

                targets = tuple(
                    ServiceTarget(
                        id=service.id,
                        url=service.url,
                        interval_seconds=service.interval_seconds,
                    )
                    for service in services
                )
        except SQLAlchemyError:
            logger.exception("Unable to load monitored services.")
            return

        active_ids = {target.id for target in targets}

        for removed_id in self._known_targets - active_ids:
            self._exporter.remove_http_probe(str(removed_id))
            self._next_checks.pop(removed_id, None)
            self._configurations.pop(removed_id, None)

        self._known_targets = active_ids

        due_targets = []

        for target in targets:
            configuration = (target.url, target.interval_seconds)

            if self._configurations.get(target.id) != configuration:
                self._configurations[target.id] = configuration
                self._next_checks[target.id] = now

            next_check = self._next_checks.get(target.id, now)

            if now >= next_check:
                due_targets.append(target)
                self._next_checks[target.id] = now + target.interval_seconds

        if due_targets:
            asyncio.run(self._run_probes(due_targets))

    async def _run_probes(self, targets: list[ServiceTarget]) -> None:
        semaphore = asyncio.Semaphore(self._max_concurrency)

        await asyncio.gather(
            *(self._run_single_probe(target, semaphore) for target in targets)
        )

    async def _run_single_probe(
        self,
        target: ServiceTarget,
        semaphore: asyncio.Semaphore,
    ) -> None:
        async with semaphore:
            started_at = time.perf_counter()

            try:
                result = await self._probe(target.url, self._settings)
            except Exception as exc:
                logger.error(
                    "Unexpected HTTP probe failure for service %s: %s",
                    target.id,
                    type(exc).__name__,
                )
                result = ProbeResult(
                    reachable=False,
                    latency_ms=(time.perf_counter() - started_at) * 1000,
                    error=ProbeErrorKind.REQUEST,
                )

            self._exporter.update_http_probe(str(target.id), result)


def run_http_monitor_loop(
    scheduler: HTTPMonitorScheduler,
    stop_event,
    tick_seconds: float = 1.0,
) -> None:
    """Run the HTTP scheduler independently of system metric collection."""
    if tick_seconds <= 0:
        raise ValueError("tick_seconds must be positive.")

    while not stop_event.is_set():
        try:
            scheduler.run_once()
        except Exception:
            logger.exception("Unexpected HTTP monitor scheduler failure.")

        stop_event.wait(tick_seconds)
