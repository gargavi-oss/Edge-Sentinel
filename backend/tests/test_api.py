from __future__ import annotations

import csv
import io
from types import SimpleNamespace

import pytest
from conftest import FakeClock, Recorder
from fastapi.testclient import TestClient
from httpx import Response

from edgesentinel.container import Container
from edgesentinel.domain.models import SessionKind


def create(client: TestClient, **body: object) -> int:
    response = client.post("/api/session", json={"kind": "test", "rig": "rig-a", **body})
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def test_empty_system(client: TestClient) -> None:
    assert client.get("/api/health").json()["link"]["state"] == "no_data"
    assert client.get("/api/latest").json()["state"] == "link_lost"
    assert client.get("/api/spectrum/latest").status_code == 404
    assert client.get("/api/sessions").json() == []
    assert len(client.get("/api/meta").json()["band_edges_hz"]) == 32


def test_session_rules(client: TestClient) -> None:
    data = client.post("/api/session", json={"kind": "data", "rig": "r"})
    assert data.status_code == 422
    assert data.json()["error"]["message"] == "A data session needs a label."
    assert client.post("/api/session", json={"kind": "data", "rig": "  "}).status_code == 422
    bad = client.post("/api/session", json={"kind": "commission", "rig": "r", "label": "imbalance"})
    assert bad.status_code == 422

    sid = create(client, kind="commission", speed_rpm=1800)
    assert client.get(f"/api/session/{sid}").json()["session"]["label"] == "healthy"
    assert client.post(f"/api/session/{sid}/stop").json()["ended_at"]
    assert client.post(f"/api/session/{sid}/stop").status_code == 409
    assert client.post("/api/session/99/stop").status_code == 404


def test_live_endpoints_use_physical_units(
    client: TestClient, recorder: Recorder, clock: FakeClock
) -> None:
    sid = recorder.session(SessionKind.DATA)
    for _ in range(12):
        recorder.second(sid)

    link = client.get("/api/health").json()["link"]
    assert link["state"] == "connected"
    assert 12.5 <= link["packet_rate_hz"] <= 13.5
    window = client.get("/api/latest").json()["window"]
    assert window["temp_c"] == 24.5
    assert window["axes"]["x"]["rms_g"] == round(300 / 8197, 5)
    assert 3.9 < client.get("/api/spectrum/latest").json()["log2_energy"]["z"][0] < 4.1

    trend = client.get("/api/windows", params={"seconds": 6, "points": 20}).json()
    assert 18 <= len(trend["points"]) <= 21
    history = client.get("/api/spectrum/history", params={"columns": 50}).json()
    assert len(history["times_ms"]) == len(history["log2_energy"]["x"]) >= 45
    assert len(history["log2_energy"]["x"][0]) == 31

    clock.advance(3)
    assert client.get("/api/health").json()["link"]["state"] == "lost"


def test_trend_ignores_windows_from_before_a_device_reset(
    client: TestClient, container: Container, recorder: Recorder
) -> None:
    sid = recorder.session(SessionKind.DATA)
    for _ in range(20):
        recorder.second(sid)
    recorder._seq = 0  # BTN0: SEQ and TS_MS restart
    for _ in range(5):
        recorder.second(sid)
    trend = client.get("/api/windows", params={"seconds": 600}).json()
    assert 65 <= sum(p["windows"] for p in trend["points"]) <= 78


def test_labels(client: TestClient, recorder: Recorder) -> None:
    sid = recorder.session(SessionKind.DATA)
    recorder.second(sid)
    body = {"session": sid, "t_start_ms": 100, "t_end_ms": 500, "label": "imbalance"}
    label = client.post("/api/label", json=body)
    assert label.status_code == 201
    assert len(client.get(f"/api/session/{sid}/labels").json()) == 1
    assert client.post("/api/label", json={**body, "t_end_ms": 50}).status_code == 422
    assert client.post("/api/label", json={**body, "label": "gremlins"}).status_code == 422
    far = {**body, "t_start_ms": 900_000, "t_end_ms": 900_001}
    assert client.post("/api/label", json=far).status_code == 422
    assert client.delete(f"/api/label/{label.json()['id']}").status_code == 204
    assert client.delete(f"/api/label/{label.json()['id']}").status_code == 404


def test_labels_must_not_overlap(client: TestClient, recorder: Recorder) -> None:
    sid = recorder.session(SessionKind.DATA)
    for _ in range(3):
        recorder.second(sid)

    def post(start: int, end: int, label: str = "imbalance") -> Response:
        body = {"session": sid, "t_start_ms": start, "t_end_ms": end, "label": label}
        return client.post("/api/label", json=body)

    assert post(500, 1000).status_code == 201
    clash = post(900, 1500, "healthy")
    assert clash.status_code == 409
    assert "0.5 s to 1.0 s" in clash.json()["error"]["message"]
    assert post(600, 700).status_code == post(100, 2000).status_code == 409
    assert post(1000, 1500, "healthy").status_code == 201  # touching is fine


def test_machine_names_keep_their_first_spelling(client: TestClient) -> None:
    create(client, rig="rig-a")
    for spelling in ("Rig-A", "rig a", " RIG_a "):
        sid = create(client, rig=spelling)
        assert client.get(f"/api/session/{sid}").json()["session"]["rig"] == "rig-a"
    sid = create(client, rig="rig-a2")
    assert client.get(f"/api/session/{sid}").json()["session"]["rig"] == "rig-a2"


def test_record_commands(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def port(device: str, vid: int | None) -> SimpleNamespace:
        return SimpleNamespace(device=device, vid=vid, description="USB")

    found = [port("/dev/b1", 0x403), port("/dev/bt", None), port("/dev/b0", 0x403)]
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: found)
    sid = create(client)
    commands = client.get(f"/api/session/{sid}/record-commands").json()
    assert [(p["port"], p["likely"]) for p in commands["detected"]] == [
        ("/dev/b0", False),
        ("/dev/b1", True),
    ]
    expected = f"-m host.ingest --port /dev/b1 --session-id {sid}"
    assert commands["detected"][1]["command"].endswith(expected)
    assert "--port PORT" in commands["template"]
    assert client.get("/api/session/99/record-commands").status_code == 404


def test_csv_export_is_raw(client: TestClient, recorder: Recorder) -> None:
    sid = recorder.session(SessionKind.DATA)
    recorder.second(sid)
    rows = list(csv.DictReader(io.StringIO(client.get(f"/api/session/{sid}/export.csv").text)))
    assert len(rows) == 13
    assert rows[0]["temp_centi"] == "2450"
    assert len(rows[0]) == 5 + 3 * 34
    assert client.get("/api/session/99/export.csv").status_code == 404


def test_alert_acknowledge(client: TestClient, container: Container, recorder: Recorder) -> None:
    recorder.commission()
    sid = recorder.session(SessionKind.DATA)
    for _ in range(8):
        recorder.second(sid, 9000)
        container.inference.tick()
    [alert] = client.get("/api/alerts").json()
    url = f"/api/alerts/{alert['id']}/acknowledge"
    assert client.post(url, json={"by": "Aev"}).json()["acknowledged_by"] == "Aev"
    assert client.post(url, json={}).status_code == 409


def test_model_and_metrics(client: TestClient, container: Container) -> None:
    assert client.get("/api/model").json()["provisional"] is True
    assert client.get("/api/model/metrics").json()["available"] is False
    path = container.settings.metrics_path
    path.write_text('{"macro_f1": 0.75, "classes": ["a"], "confusion_matrix": [[3]], "extra": 1}')
    assert client.get("/api/model/metrics").json()["metrics"]["macro_f1"] == 0.75
    path.write_text("{broken")
    assert client.get("/api/model/metrics").status_code == 422
