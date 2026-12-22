"""Alerts, the active model and its evaluation."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import ValidationError

from edgesentinel.api.dependencies import ContainerDep
from edgesentinel.api.schemas import AcknowledgeIn, AlertOut, Metrics, MetricsOut, ModelOut
from edgesentinel.domain.errors import RuleViolationError

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/alerts", tags=["alerts"])
def list_alerts(
    c: ContainerDep, limit: Annotated[int, Query(ge=1, le=1000)] = 200
) -> list[AlertOut]:
    return [AlertOut.of(alert) for alert in c.alerts.list(limit)]


@router.post("/alerts/{alert_id}/acknowledge", tags=["alerts"])
def acknowledge_alert(alert_id: int, body: AcknowledgeIn, c: ContainerDep) -> AlertOut:
    return AlertOut.of(c.alerts.acknowledge(alert_id, body.by))


@router.get("/model", tags=["model"])
def get_model(c: ContainerDep) -> ModelOut:
    return ModelOut.of(c.models.active.info, c.models.load_error)


@router.post("/model/reload", tags=["model"])
def reload_model(c: ContainerDep) -> ModelOut:
    return ModelOut.of(c.models.reload().info, None)


@router.get("/model/metrics", tags=["model"])
def get_metrics(c: ContainerDep) -> MetricsOut:
    path = c.settings.metrics_path
    if not path.exists():
        return MetricsOut(available=False, metrics=None)
    try:
        metrics = Metrics.model_validate_json(path.read_bytes())
    except ValidationError as error:
        log.warning("cannot read %s: %s", path, error)
        raise RuleViolationError(
            f"{path.name} does not have the expected format (docs/ml-integration.md)."
        ) from error
    return MetricsOut(available=True, metrics=metrics)
