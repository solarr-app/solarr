"""Host startup and shutdown lifecycle for the FastAPI application."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from solarr import __version__
from solarr.accounts.service import AccountService, InitialAdmin, generate_setup_code
from solarr.api.services import HostOptions, HostResources, build_services
from solarr.compat.queue import StatusCache
from solarr.events import EventBus
from solarr.host import DatabaseLease
from solarr.plugins.default_sources import (
    offer_default_metadata_sources,
    offer_missed_quality_profiles,
)
from solarr.system.diagnostics import HealthCheckMonitor, HeldRecords, ProviderSource

logger = logging.getLogger("solarr.api")


def _log_startup(database: Path, providers: Mapping[str, ProviderSource]) -> None:
    """One line saying what came up, so a restart is visible in the log.

    Each plugin kind gives its running count and names any instance that
    could not start; disabled ones are counted, never contacted.
    """

    kinds: list[str] = []
    for kind, source in providers.items():
        statuses = source.list()
        running = sum(1 for status in statuses if status.status == "available")
        text = f"{kind} {running} running"
        if disabled := sum(1 for status in statuses if status.status == "disabled"):
            text += f", {disabled} disabled"
        if unavailable := [s.instance.name for s in statuses if s.status == "unavailable"]:
            text += f", unavailable: {', '.join(unavailable)}"
        kinds.append(text)
    logger.info(
        "Solarr %s started with data in %s; %s", __version__, database.parent, "; ".join(kinds)
    )


def _seed_first_admin(accounts: AccountService, admin: InitialAdmin) -> None:
    """Create the deployment's first administrator, only on a host with none (ADR-0066)."""

    created = accounts.seed_first_admin(admin.username, admin.password)
    if created is None:
        logger.info("SOLARR_ADMIN_USERNAME is set but this host already has accounts; ignoring it")
    else:
        logger.info(
            "Created the first administrator %r from SOLARR_ADMIN_USERNAME", created.username
        )


def _warn_open_first_run(web_url: str | None, setup_code: str) -> None:
    """Hand the operator the setup code, where an operator looks (ADR-0066).

    Logged to the host's own log and to the server console, which an operator
    starting ``serve`` by hand reads, and the diagnostic log does not reach.
    The code is the log's to show: nothing else ever logs it.
    """

    where = "the web UI" if web_url is None else web_url
    message = (
        f"No administrator yet. Open {where} and create one now with setup code "
        f"{setup_code} (valid until an administrator exists; restarting issues a new "
        "code). Automated deployments seed it with SOLARR_ADMIN_USERNAME and "
        "SOLARR_ADMIN_PASSWORD_FILE instead, or run "
        "'solarr --database PATH user create NAME --role admin' with the host stopped."
    )
    logger.warning(message)
    logging.getLogger("uvicorn.error").warning(message)


def _shutdown(
    resources: HostResources,
    events: EventBus,
    queue_statuses: Mapping[str, StatusCache],
) -> None:
    # A start that failed before the log handlers were attached still says
    # what preparation did, wherever the handlers there are let it.
    resources.prepared_records.replay()
    # Quiesce producers before draining jobs. Keep the channel and event
    # subscribers available to work that is already admitted.
    if resources.scheduler is not None:
        resources.scheduler.stop()
    if resources.health_monitor is not None:
        resources.health_monitor.shutdown()
    if resources.acquisition_monitor is not None:
        resources.acquisition_monitor.shutdown()
    for statuses in queue_statuses.values():
        statuses.close()
    if resources.removal_runner is not None:
        resources.removal_runner.shutdown()
    if resources.jobs is not None:
        resources.jobs.shutdown()
    if resources.scheduler is not None:
        resources.scheduler.shutdown()
    if resources.search_operations is not None:
        resources.search_operations.shutdown()
    if resources.notification_subscription is not None:
        events.unsubscribe(resources.notification_subscription)
        resources.notification_subscription = None
    if resources.notifiers is not None:
        resources.notifiers.drain_deliveries()
    if resources.media_server_updates is not None:
        resources.media_server_updates.shutdown()
    for stop_startup in resources.stop_plugin_startups:
        stop_startup()
    if resources.installed is not None:
        resources.installed.channel.shutdown()
    for join_startup in resources.join_plugin_startups:
        join_startup()
    if resources.media_analysis is not None:
        resources.media_analysis.shutdown()
    for subscription in resources.analysis_subscriptions:
        events.unsubscribe(subscription)
    resources.analysis_subscriptions = ()
    if resources.activity is not None:
        resources.activity.detach()
    if resources.engine is not None:
        resources.engine.dispose()
    if resources.log_files is not None:
        resources.log_files.detach()
    if resources.diagnostic_log is not None:
        resources.diagnostic_log.detach()
    resources.lease.close()


def build_lifespan(
    options: HostOptions,
    queue_statuses: Mapping[str, StatusCache],
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    """Build the FastAPI lifespan context manager for one host instance."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        lease = DatabaseLease(options.database).acquire()
        for statuses in queue_statuses.values():
            statuses.open()
        # What preparing managed plugins logs (rebuilds, changed dependencies,
        # pruning) waits for the redacting handlers attached during build.
        resources = HostResources(
            lease=lease,
            prepared_records=HeldRecords(logging.getLogger("solarr")),
        )
        try:
            host_runtime = build_services(options, resources, lambda: app.state.runtime)
            assert resources.engine is not None
            app.state.runtime = host_runtime
            offer_default_metadata_sources(
                resources.engine, host_runtime.writes, host_runtime.metadata_providers
            )
            offer_missed_quality_profiles(
                resources.engine,
                host_runtime.writes,
                host_runtime.profiles,
                {
                    kind.owner: kind.quality_domain
                    for kind in host_runtime.media_types.descriptors
                    if kind.optional
                },
            )
            _log_startup(options.database, resources.providers)
            if options.initial_admin is not None:
                _seed_first_admin(host_runtime.accounts, options.initial_admin)
            if host_runtime.accounts.setup_required():
                # In memory only: a restart issues a new code and the old dies.
                app.state.setup_code = generate_setup_code()
                _warn_open_first_run(options.web_url, app.state.setup_code)
            # Before the monitor, which would import over an unfinished one.
            host_runtime.imports.units.finish_all()
            assert resources.acquisition_monitor is not None
            resources.acquisition_monitor.start()
            if options.health_check_interval is not None:
                resources.health_monitor = HealthCheckMonitor(
                    host_runtime.diagnostics, interval=options.health_check_interval
                )
                resources.health_monitor.start()
            if options.scheduled_tasks:
                # Imports queue files for analysis only on a host that runs its
                # own tasks; the hourly pass reads what others placed.
                assert resources.media_analysis is not None
                assert resources.scheduler is not None
                resources.analysis_subscriptions = resources.media_analysis.subscribe(
                    options.events
                )
                resources.media_analysis.start()
                resources.scheduler.start()
            yield
        finally:
            _shutdown(resources, options.events, queue_statuses)

    return lifespan
