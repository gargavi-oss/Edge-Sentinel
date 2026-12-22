"""Composition root: the only place that knows which classes implement which ports."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from edgesentinel.application.inference import (
    AlertRecorder,
    InferenceMonitor,
    InferenceService,
    InferenceWorker,
    ModelRegistry,
)
from edgesentinel.application.ingest import IngestService
from edgesentinel.application.monitoring import AlertService, MonitoringService
from edgesentinel.application.ports import Clock
from edgesentinel.application.sessions import SessionService
from edgesentinel.config import Settings
from edgesentinel.domain.errors import ModelLoadError
from edgesentinel.infrastructure.clock import SystemClock
from edgesentinel.infrastructure.ml.baseline_detector import BaselineDeviationDetector
from edgesentinel.infrastructure.ml.bundle_detector import JoblibBundleLoader
from edgesentinel.infrastructure.persistence.database import Database
from edgesentinel.infrastructure.persistence.repositories import (
    SqliteAlertRepository,
    SqliteInferenceRepository,
    SqliteIngestStatsRepository,
    SqliteLabelRepository,
    SqliteSessionRepository,
    SqliteWindowRepository,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    database: Database
    sessions: SessionService
    monitoring: MonitoringService
    alerts: AlertService
    ingest: IngestService
    models: ModelRegistry
    inference: InferenceService
    worker: InferenceWorker


def build_container(settings: Settings | None = None, clock: Clock | None = None) -> Container:
    settings = settings or Settings()
    clock = clock or SystemClock()

    database = Database(settings.db_path)
    database.migrate()
    sessions = SqliteSessionRepository(database)
    windows = SqliteWindowRepository(database)
    labels = SqliteLabelRepository(database)
    stats = SqliteIngestStatsRepository(database)
    results = SqliteInferenceRepository(database)
    alerts = SqliteAlertRepository(database)

    models = ModelRegistry(
        loader=JoblibBundleLoader(settings.model_path, settings.vectorizer),
        fallback=BaselineDeviationDetector(sessions, windows),
    )
    inference_monitor = InferenceMonitor()
    inference = InferenceService(
        sessions, windows, results, alerts, models, clock, listeners=[AlertRecorder(alerts)]
    )
    return Container(
        settings=settings,
        database=database,
        sessions=SessionService(sessions, windows, labels, stats, clock),
        monitoring=MonitoringService(sessions, windows, stats, results, inference_monitor, clock),
        alerts=AlertService(alerts, clock),
        ingest=IngestService(sessions, windows, stats, clock),
        models=models,
        inference=inference,
        worker=InferenceWorker(inference, inference_monitor, settings.inference_interval_s),
    )


def load_model(container: Container) -> None:
    """Start-up load. A broken bundle is reported on the Model page, not fatal."""
    try:
        container.models.reload()
    except ModelLoadError as error:
        log.error("model bundle not loaded, using the built-in detector: %s", error)
