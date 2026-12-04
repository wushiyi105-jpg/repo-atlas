"""Plain records exchanged between use cases and storage adapters."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RepositoryRecord:
    id: str
    name: str
    root_path: str
    created_at: str
    snapshot_count: int = 0
    latest_snapshot_id: str = ""
    latest_snapshot_at: str = ""


@dataclass(frozen=True)
class SnapshotRecord:
    id: str
    repository_id: str
    repository_name: str
    label: str
    created_at: str
    module_count: int
    edge_count: int
    file_count: int


@dataclass(frozen=True)
class FileRecord:
    id: str
    snapshot_id: str
    path: str
    module_name: str
    sha256: str
    text: str
    is_package: bool
    symbols: tuple[dict, ...]
    imports: tuple[dict, ...]
    error: str
    line_count: int


@dataclass(frozen=True)
class EdgeRecord:
    source_path: str
    target_path: str
    line: int
    evidence_kind: str = "static_import"


@dataclass(frozen=True)
class GuideRecord:
    id: str
    snapshot_id: str
    task_id: str
    title: str
    goal: str
    status: str
    current_revision: int
    created_at: str
    updated_at: str
    sections: tuple[dict, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AIConfigRecord:
    base_url: str
    model: str
    encrypted_key: str
    key_hint: str
    verified_at: str
    updated_at: str


@dataclass(frozen=True)
class TaskRecord:
    id: str
    snapshot_id: str
    goal: str
    scope: tuple[str, ...]
    status: str
    step: str
    attempts: int
    max_attempts: int
    config_fingerprint: str
    model_attempts: int
    model_successes: int
    deadline_at: float
    lease_owner: str
    lease_until: float
    cancel_requested: bool
    checkpoint: dict
    result_guide_id: str
    error: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ConfirmationRecord:
    id: str
    goal: str
    snapshot_id: str
    scope: tuple[str, ...]
    config_fingerprint: str
    expires_at: float
    used: bool
    task_id: str = ""


@dataclass(frozen=True)
class PreferenceRecord:
    display_name: str
    default_view: str
    export_format: str
    updated_at: str
