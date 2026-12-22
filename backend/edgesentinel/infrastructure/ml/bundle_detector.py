"""Adapter for S1's ``model.joblib`` (handbook 7.5)."""

from __future__ import annotations

import importlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from edgesentinel.application.ports import AnomalyDetector
from edgesentinel.domain.errors import ModelLoadError
from edgesentinel.domain.models import Assessment, FeatureWindow, ModelInfo

FloatArray = NDArray[np.float64]
# S1's function: (windows, that rig's baseline) -> array of shape (len(windows), 81).
Vectorizer = Callable[[Sequence[FeatureWindow], FloatArray], FloatArray]


@dataclass(frozen=True, slots=True)
class ModelBundle:
    clf: Any
    iso: Any
    thr: float
    thr_by_rig: Mapping[str, float]
    baselines: Mapping[str, FloatArray]
    classes: tuple[str, ...]
    version: str

    @classmethod
    def from_mapping(cls, raw: object) -> ModelBundle:
        if not isinstance(raw, Mapping):
            raise ModelLoadError("The bundle must be a dict (handbook 7.5).")
        required = ("clf", "iso", "thr", "thr_by_rig", "baselines", "classes", "version")
        missing = [key for key in required if key not in raw]
        if missing:
            raise ModelLoadError(f"The bundle is missing: {', '.join(missing)}.")
        classes = tuple(str(name) for name in raw["classes"])
        if len(classes) != len(raw["clf"].classes_):
            raise ModelLoadError("'classes' does not match the classifier's classes.")
        return cls(
            clf=raw["clf"],
            iso=raw["iso"],
            thr=float(raw["thr"]),
            thr_by_rig=dict(raw["thr_by_rig"]),
            baselines={rig: np.asarray(b, dtype=np.float64) for rig, b in raw["baselines"].items()},
            classes=classes,
            version=str(raw["version"]),
        )


class BundleDetector:
    def __init__(self, bundle: ModelBundle, vectorize: Vectorizer) -> None:
        self._bundle = bundle
        self._vectorize = vectorize

    @property
    def info(self) -> ModelInfo:
        return ModelInfo(
            version=self._bundle.version,
            kind="bundle",
            provisional=False,
            classes=self._bundle.classes,
            description=(
                "IsolationForest decides whether the machine is abnormal; "
                "the classifier names the likely condition."
            ),
        )

    def assess(self, rig: str, windows: Sequence[FeatureWindow]) -> Assessment | None:
        baseline = self._bundle.baselines.get(rig)
        if baseline is None:
            return None
        vectors = np.asarray(self._vectorize(windows, baseline), dtype=np.float64)
        expected = (len(windows), baseline.shape[0])
        if vectors.shape != expected:
            raise ValueError(f"vectorizer returned shape {vectors.shape}, expected {expected}")
        score = float(np.median(-self._bundle.iso.score_samples(vectors)))
        probabilities = self._bundle.clf.predict_proba(vectors).mean(axis=0)
        best = int(np.argmax(probabilities))
        return Assessment(
            score=score,
            threshold=self._bundle.thr_by_rig.get(rig, self._bundle.thr),
            label=self._bundle.classes[best],
            confidence=float(probabilities[best]),
        )


class JoblibBundleLoader:
    """Loads the bundle from the configured path only.

    joblib runs code from the file it opens, so the path is never taken from an
    API request.
    """

    def __init__(self, path: Path, vectorizer: str) -> None:
        self._path = path
        self._vectorizer = vectorizer

    def load(self) -> AnomalyDetector | None:
        if not self._path.exists():
            return None
        vectorize = self._import_vectorizer()
        try:
            import joblib

            raw = joblib.load(self._path)
        except ImportError as error:
            raise ModelLoadError(
                f"Cannot import {error.name}. Install it with: pip install -e '.[ml]'"
            ) from error
        except Exception as error:  # a damaged pickle can raise anything
            raise ModelLoadError(f"Cannot read {self._path}: {error}") from error
        return BundleDetector(ModelBundle.from_mapping(raw), vectorize)

    def _import_vectorizer(self) -> Vectorizer:
        module_name, _, function_name = self._vectorizer.partition(":")
        if not module_name or not function_name:
            raise ModelLoadError(
                "A model bundle exists but EDGESENTINEL_VECTORIZER is not set to 'module:function'."
            )
        try:
            function = getattr(importlib.import_module(module_name), function_name)
        except (ImportError, AttributeError) as error:
            raise ModelLoadError(f"Cannot import {self._vectorizer}: {error}") from error
        if not callable(function):
            raise ModelLoadError(f"{self._vectorizer} is not a function.")
        return function  # type: ignore[no-any-return]
