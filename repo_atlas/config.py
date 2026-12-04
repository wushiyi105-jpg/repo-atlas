"""Runtime configuration with local-first defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_url: str
    data_dir: Path
    secret_key: str
    model_mode: str = "live"
    port: int = 8041
    confirmation_ttl_seconds: int = 900
    max_model_calls: int = 8
    task_deadline_seconds: int = 600

    @classmethod
    def from_env(cls) -> "Settings":
        data_dir = Path(os.environ.get("REPO_ATLAS_DATA_DIR", "data")).resolve()
        data_dir.mkdir(parents=True, exist_ok=True)
        return cls(
            db_url=os.environ.get("REPO_ATLAS_DB_URL", f"sqlite:///{(data_dir / 'repo_atlas.db').as_posix()}"),
            data_dir=data_dir,
            secret_key=os.environ.get("REPO_ATLAS_SECRET_KEY", ""),
            model_mode=os.environ.get("REPO_ATLAS_MODEL_MODE", "live"),
            port=int(os.environ.get("REPO_ATLAS_PORT", "8041")),
            task_deadline_seconds=int(os.environ.get("REPO_ATLAS_TASK_DEADLINE_SECONDS", "600")),
        )
