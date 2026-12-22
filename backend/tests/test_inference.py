from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
from conftest import FakeClock, Recorder

from edgesentinel.container import Container
from edgesentinel.domain.errors import ModelLoadError
from edgesentinel.domain.models import (
    DisplayState,
    FeatureWindow,
    MachineState,
    SessionKind,
)
from edgesentinel.infrastructure.ml.bundle_detector import JoblibBundleLoader

HEALTHY, FAULTY = 4000, 9000


def run(
    container: Container, recorder: Recorder, sid: int, seconds: int, level: int, flags: int = 0
) -> list[DisplayState]:
    states = []
    for _ in range(seconds):
        recorder.second(sid, level, flags)
        container.inference.tick()
        states.append(container.monitoring.live().state)
    return states


def test_fault_raises_and_clears_an_alarm(container: Container, recorder: Recorder) -> None:
    recorder.commission()
    sid = recorder.session(SessionKind.DATA)
    assert set(run(container, recorder, sid, 20, HEALTHY)) == {DisplayState.NORMAL}

    states = run(container, recorder, sid, 10, FAULTY)
    assert DisplayState.WATCH in states
    assert states[-1] is DisplayState.ALARM
    [alert] = container.alerts.list(10)
    assert (alert.severity, alert.closed_at) == (MachineState.ALARM, None)

    assert run(container, recorder, sid, 20, HEALTHY)[-1] is DisplayState.NORMAL
    [alert] = container.alerts.list(10)
    assert alert.closed_at is not None


def test_uncommissioned_rig_has_no_state(container: Container, recorder: Recorder) -> None:
    sid = recorder.session(SessionKind.DATA, rig="rig-new")
    assert run(container, recorder, sid, 5, FAULTY)[-1] is DisplayState.NOT_COMMISSIONED
    assert container.alerts.list(10) == []


@pytest.mark.parametrize("flag", [1, 2])
def test_flagged_windows_never_alarm(container: Container, recorder: Recorder, flag: int) -> None:
    recorder.commission()
    sid = recorder.session(SessionKind.DATA)
    assert run(container, recorder, sid, 15, FAULTY, flag)[-1] is DisplayState.NORMAL
    inference = container.monitoring.live().inference
    assert inference is not None
    assert inference.windows_used == 0
    assert set(inference.windows_skipped) == {"SAT" if flag == 1 else "OVR"}


def test_test_session_and_lost_link(
    container: Container, recorder: Recorder, clock: FakeClock
) -> None:
    sid = recorder.session(SessionKind.TEST)
    assert run(container, recorder, sid, 3, HEALTHY, 8)[-1] is DisplayState.TEST_MODE
    clock.advance(2.5)
    assert container.monitoring.live().state is DisplayState.LINK_LOST
    assert container.inference.tick() is None


def test_failing_model_is_shown_instead_of_the_last_verdict(
    container: Container, recorder: Recorder
) -> None:
    class Broken:
        info = container.models.active.info

        def assess(self, *_: object) -> None:
            raise ValueError("vectorizer returned shape (13, 80)")

    recorder.commission()
    sid = recorder.session(SessionKind.DATA)
    assert run(container, recorder, sid, 3, HEALTHY)[-1] is DisplayState.NORMAL
    working, container.models._active = container.models._active, Broken()

    states = []
    for _ in range(4):
        recorder.second(sid)
        container.worker.run_once()
        states.append(container.monitoring.live().state)
    assert states[0] is DisplayState.NORMAL  # one failure is tolerated
    assert states[-1] is DisplayState.MODEL_ERROR
    assert "80" in (container.monitoring.health().inference_error or "")

    container.models._active = working
    recorder.second(sid)
    container.worker.run_once()
    assert container.monitoring.live().state is DisplayState.NORMAL


def test_commissioning_is_never_judged(container: Container, recorder: Recorder) -> None:
    recorder.commission()
    sid = recorder.session(SessionKind.COMMISSION)  # e.g. a new speed
    assert set(run(container, recorder, sid, 10, FAULTY)) == {DisplayState.COMMISSIONING}
    assert container.alerts.list(10) == []


def vectorize(windows: Sequence[FeatureWindow], baseline: np.ndarray) -> np.ndarray:
    """Test stand-in for S1's function."""
    bands = np.array([w.packet.x.bands for w in windows], dtype=float) / 1024
    return np.resize(bands, (len(windows), 81)) - baseline


def test_s1_bundle_plugs_in(container: Container, recorder: Recorder) -> None:
    joblib = pytest.importorskip("joblib")
    ensemble = pytest.importorskip("sklearn.ensemble")
    rng = np.random.default_rng(0)
    healthy, faulty = rng.normal(0, 0.1, (200, 81)), rng.normal(4.9, 0.1, (200, 81))
    iso = ensemble.IsolationForest(random_state=0).fit(healthy)
    clf = ensemble.RandomForestClassifier(20, random_state=0).fit(
        np.vstack([healthy, faulty]), [0] * 200 + [1] * 200
    )
    baseline = np.resize((4050 + np.arange(31)) / 1024, 81)
    bundle = {
        "clf": clf,
        "iso": iso,
        "thr": 0.9,
        "thr_by_rig": {"rig-a": 0.6},
        "baselines": {"rig-a": baseline},
        "classes": ["healthy", "imbalance"],
        "version": "t1",
    }
    path = container.settings.model_path
    joblib.dump(bundle, path)

    with pytest.raises(ModelLoadError, match="VECTORIZER"):
        container.models.reload()
    assert container.models.active.info.provisional  # still in service

    container.models._loader = JoblibBundleLoader(path, "test_inference:vectorize")
    assert container.models.reload().info.version == "t1"
    sid = recorder.session(SessionKind.DATA)
    assert run(container, recorder, sid, 5, HEALTHY)[-1] is DisplayState.NORMAL
    assert run(container, recorder, sid, 8, FAULTY)[-1] is DisplayState.ALARM
    assert container.alerts.list(1)[0].label == "imbalance"


def test_damaged_bundle_is_a_clean_error(tmp_path: Path) -> None:
    pytest.importorskip("joblib")
    path = tmp_path / "model.joblib"
    path.write_bytes(b"not a model")
    with pytest.raises(ModelLoadError, match="Cannot read"):
        JoblibBundleLoader(path, "test_inference:vectorize").load()
