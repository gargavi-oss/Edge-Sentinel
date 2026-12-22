"""Settings from the environment or ``.env`` (prefix ``EDGESENTINEL_``)."""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="EDGESENTINEL_", env_file=".env", extra="ignore", protected_namespaces=()
    )

    db_path: Path = Path("data/edgesentinel.db")
    host: str = "127.0.0.1"
    port: int = 8000
    model_path: Path = Path("artifacts/model.joblib")
    metrics_path: Path = Path("artifacts/metrics.json")
    vectorizer: str = ""
    frontend_dist: Path = Path("../frontend/dist")
    inference_interval_s: float = 1.0
