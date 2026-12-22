# Adding the ML model (S1 to S2)

Until a bundle exists, a built-in detector compares live data with the machine's
own commissioning sessions. The Model page marks it as provisional. It cannot
name faults, and its threshold is a placeholder: S1 decides what is an alarm.

## 1. Provide the bundle

Save the dict from handbook 7.5 to `backend/artifacts/model.joblib`:

| Key | Meaning |
|---|---|
| `clf` | Classifier with `predict_proba` on the 81-dim vector |
| `iso` | IsolationForest; the score is `-score_samples` |
| `thr`, `thr_by_rig` | Global threshold, and per machine (used first) |
| `baselines` | Machine name to 81-dim baseline |
| `classes` | Names in the order of `clf.classes_` |
| `version` | Shown on the Model page |

A machine that is not in `baselines` shows "Not commissioned". Machine names must
match the `rig` field of the sessions exactly.

## 2. Provide the vector function

The handbook does not define the 81 features; `ml/dataset.py` does. So the backend
calls S1's function and never guesses:

```python
def to_vectors(windows, baseline):
    """windows: list of FeatureWindow; baseline: this machine's 81-dim array.
    Return an array of shape (len(windows), 81), already baseline-normalised."""
```

Raw integers are in `window.packet.x.rms`, `.mean`, `.peak`, `.bands[0..30]`,
and the same for `y` and `z`. Use the same code as in training. Then set in
`backend/.env`:

```
EDGESENTINEL_VECTORIZER=ml.dataset:to_vectors
```

The module must be importable: install it into the environment, or add the
repository root to `PYTHONPATH`.

## 3. Load it

Press **Reload model** on the Model page, or `POST /api/model/reload`. If loading fails,
the page says why and the previous model stays in use. joblib runs code from the
file it opens, so load only bundles your own team made.

## 4. Show the evaluation

Write `backend/artifacts/metrics.json`. Every key is optional:

```json
{
  "model_version": "icd1.0-rig-2027-01-29",
  "split": "leave-one-session-out",
  "accuracy": 0.0,
  "macro_f1": 0.0,
  "false_alarm_rate": 0.0,
  "classes": ["healthy", "imbalance"],
  "per_class_recall": {"healthy": 0.0, "imbalance": 0.0},
  "confusion_matrix": [[0, 0], [0, 0]]
}
```

Rows of the matrix are true classes, columns are predictions.

## A different kind of model

Write a class with `info` and `assess(rig, windows)` (`AnomalyDetector` in
`application/ports.py`) and return it from a loader in `container.py`. Alerts,
hysteresis and the dashboard work unchanged.
