"""Live data, link health and device counters."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from edgesentinel.api.dependencies import ContainerDep
from edgesentinel.api.schemas import (
    HealthOut,
    IngestStatsOut,
    LatestOut,
    MetaOut,
    SpectrumHistoryOut,
    SpectrumOut,
    TrendOut,
    TrendPointOut,
)
from edgesentinel.domain import icd
from edgesentinel.domain.models import FAULT_CLASSES

router = APIRouter(tags=["live"])

SessionId = Annotated[int | None, Query(description="Default: the live session")]
Seconds = Annotated[
    float | None, Query(gt=0, le=86_400, description="Newest part only. Default: whole session")
]


@router.get("/meta")
def meta(c: ContainerDep) -> MetaOut:
    return MetaOut(
        icd_version=icd.ICD_VERSION,
        schema_version=c.database.schema_version(),
        band_edges_hz=[round(hz, 1) for hz in icd.BAND_EDGES_HZ],
        packet_rate_hz=round(icd.PACKET_RATE_HZ, 3),
        link_timeout_s=icd.LINK_TIMEOUT_S,
        labels=list(FAULT_CLASSES),
    )


@router.get("/health")
def health(c: ContainerDep) -> HealthOut:
    return HealthOut.of(c.monitoring.health(), c.worker.is_running)


@router.get("/latest")
def latest(c: ContainerDep) -> LatestOut:
    return LatestOut.of(c.monitoring.live())


@router.get("/windows")
def windows(
    c: ContainerDep,
    session_id: SessionId = None,
    seconds: Seconds = None,
    points: Annotated[int, Query(ge=10, le=5000)] = 600,
) -> TrendOut:
    sid, bucket_ms, trend = c.monitoring.trend(session_id, seconds, points)
    return TrendOut(
        session_id=sid, bucket_ms=bucket_ms, points=[TrendPointOut.of(p) for p in trend]
    )


@router.get("/spectrum/latest")
def spectrum_latest(c: ContainerDep) -> SpectrumOut:
    return SpectrumOut.of(c.monitoring.latest_window())


@router.get("/spectrum/history")
def spectrum_history(
    c: ContainerDep,
    session_id: SessionId = None,
    seconds: Seconds = None,
    columns: Annotated[int, Query(ge=10, le=600)] = 240,
) -> SpectrumHistoryOut:
    return SpectrumHistoryOut.of(c.monitoring.band_history(session_id, seconds, columns))


@router.get("/ingest/history")
def ingest_history(
    c: ContainerDep,
    session_id: SessionId = None,
    limit: Annotated[int, Query(ge=1, le=10_000)] = 360,
) -> list[IngestStatsOut]:
    return [IngestStatsOut.of(s) for s in c.monitoring.ingest_history(session_id, limit)]
