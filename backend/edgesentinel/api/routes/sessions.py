"""Recording sessions, labels and CSV export."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator

from fastapi import APIRouter, status
from fastapi.responses import StreamingResponse

from edgesentinel.api.dependencies import ContainerDep
from edgesentinel.api.schemas import (
    LabelIn,
    LabelOut,
    RecordCommandOut,
    RecordCommandsOut,
    SessionIn,
    SessionOut,
    SessionOverviewOut,
)
from edgesentinel.domain import icd
from edgesentinel.domain.models import FeatureWindow
from edgesentinel.infrastructure.sources.ports import ingest_command, list_usb_ports

router = APIRouter(tags=["sessions"])

_CSV_ROWS_PER_CHUNK = 500


@router.post("/session", status_code=status.HTTP_201_CREATED)
def create_session(body: SessionIn, c: ContainerDep) -> SessionOut:
    return SessionOut.of(c.sessions.create(body.to_draft()))


@router.get("/sessions")
def list_sessions(c: ContainerDep) -> list[SessionOverviewOut]:
    return [SessionOverviewOut.of(o) for o in c.sessions.list_overviews()]


@router.get("/session/{session_id}")
def get_session(session_id: int, c: ContainerDep) -> SessionOverviewOut:
    return SessionOverviewOut.of(c.sessions.overview(session_id))


@router.get("/session/{session_id}/record-commands")
def record_commands(session_id: int, c: ContainerDep) -> RecordCommandsOut:
    c.sessions.get(session_id)
    return RecordCommandsOut(
        detected=[
            RecordCommandOut(
                port=port.device,
                description=port.description,
                likely=port.likely,
                command=ingest_command(port.device, session_id),
            )
            for port in list_usb_ports()
        ],
        template=ingest_command("PORT", session_id),
    )


@router.post("/session/{session_id}/stop")
def stop_session(session_id: int, c: ContainerDep) -> SessionOut:
    return SessionOut.of(c.sessions.stop(session_id))


@router.get("/session/{session_id}/export.csv", response_class=StreamingResponse)
def export_csv(session_id: int, c: ContainerDep) -> StreamingResponse:
    """Every stored field as the raw integer from the packet."""
    return StreamingResponse(
        _csv_chunks(c.sessions.export(session_id)),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="edgesentinel-session-{session_id}.csv"'
        },
    )


@router.get("/session/{session_id}/labels")
def list_labels(session_id: int, c: ContainerDep) -> list[LabelOut]:
    return [LabelOut.of(label) for label in c.sessions.labels(session_id)]


@router.post("/label", status_code=status.HTTP_201_CREATED)
def create_label(body: LabelIn, c: ContainerDep) -> LabelOut:
    return LabelOut.of(c.sessions.add_label(body.to_draft()))


@router.delete("/label/{label_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_label(label_id: int, c: ContainerDep) -> None:
    c.sessions.delete_label(label_id)


def _csv_chunks(windows: Iterator[FeatureWindow]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["seq", "ts_ms", "rx_time", "temp_centi", "flags"]
        + [
            f"{axis}_{field}"
            for axis in icd.AXES
            for field in ("mean", "peak", "rms", *(f"band_{b}" for b in range(icd.NUM_BANDS)))
        ]
    )
    for count, window in enumerate(windows, start=1):
        p = window.packet
        row: list[object] = [p.seq, p.ts_ms, window.rx_time.isoformat(), p.temp_centi, p.flags]
        for name in icd.AXES:
            axis = p.axis(name)
            row += [axis.mean, axis.peak, axis.rms, *axis.bands]
        writer.writerow(row)
        if count % _CSV_ROWS_PER_CHUNK == 0:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate()
    yield buffer.getvalue()
