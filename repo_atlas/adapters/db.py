"""SQLite-backed persistence for repositories, snapshots, guides and tasks."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    and_,
    create_engine,
    func,
    or_,
    select,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from repo_atlas.domain.errors import NotFound, RevisionConflict
from repo_atlas.domain.models import Snapshot
from repo_atlas.domain.records import (
    AIConfigRecord,
    ConfirmationRecord,
    EdgeRecord,
    FileRecord,
    GuideRecord,
    PreferenceRecord,
    RepositoryRecord,
    SnapshotRecord,
    TaskRecord,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


class Base(DeclarativeBase):
    pass


class RepositoryModel(Base):
    __tablename__ = "repositories"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    root_path: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class SnapshotModel(Base):
    __tablename__ = "snapshots"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    repository_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    module_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_json: Mapped[str] = mapped_column(Text, default="[]")
    unresolved_json: Mapped[str] = mapped_column(Text, default="[]")


class FileVersionModel(Base):
    __tablename__ = "file_versions"
    __table_args__ = (UniqueConstraint("snapshot_id", "path", name="uq_file_snapshot_path"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"), index=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    module_name: Mapped[str] = mapped_column(String(300), default="")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_package: Mapped[bool] = mapped_column(Boolean, default=False)
    symbols_json: Mapped[str] = mapped_column(Text, default="[]")
    imports_json: Mapped[str] = mapped_column(Text, default="[]")
    error: Mapped[str] = mapped_column(Text, default="")
    line_count: Mapped[int] = mapped_column(Integer, default=0)


class EdgeModel(Base):
    __tablename__ = "module_edges"
    __table_args__ = (Index("ix_edge_snapshot_source", "snapshot_id", "source_path"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"), index=True)
    source_path: Mapped[str] = mapped_column(Text, nullable=False)
    target_path: Mapped[str] = mapped_column(Text, nullable=False)
    line: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_kind: Mapped[str] = mapped_column(String(40), default="static_import")


class GuideModel(Base):
    __tablename__ = "guides"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"), index=True)
    task_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    goal: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    current_revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class GuideRevisionModel(Base):
    __tablename__ = "guide_revisions"
    __table_args__ = (UniqueConstraint("guide_id", "revision", name="uq_guide_revision"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    guide_id: Mapped[str] = mapped_column(ForeignKey("guides.id", ondelete="CASCADE"), index=True)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    sections_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    note: Mapped[str] = mapped_column(String(240), default="manual edit")


class AIConfigModel(Base):
    __tablename__ = "ai_configs"
    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="local")
    base_url: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(160), default="")
    encrypted_key: Mapped[str] = mapped_column(Text, default="")
    key_hint: Mapped[str] = mapped_column(String(40), default="")
    verified_at: Mapped[str] = mapped_column(String(40), default="")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class TaskModel(Base):
    __tablename__ = "exploration_tasks"
    __table_args__ = (Index("ix_task_status_lease", "status", "lease_until"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"), index=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    scope_json: Mapped[str] = mapped_column(Text, default="[]")
    status: Mapped[str] = mapped_column(String(24), default="queued")
    step: Mapped[str] = mapped_column(String(80), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    config_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    model_attempts: Mapped[int] = mapped_column(Integer, default=0)
    model_successes: Mapped[int] = mapped_column(Integer, default=0)
    deadline_at: Mapped[float] = mapped_column(Float, default=0.0)
    lease_owner: Mapped[str] = mapped_column(String(64), default="")
    lease_until: Mapped[float] = mapped_column(Float, default=0.0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    checkpoint_json: Mapped[str] = mapped_column(Text, default="{}")
    result_guide_id: Mapped[str] = mapped_column(String(40), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ConfirmationModel(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_id: Mapped[str] = mapped_column(String(40), nullable=False)
    scope_json: Mapped[str] = mapped_column(Text, nullable=False)
    config_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[float] = mapped_column(Float, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    task_id: Mapped[str] = mapped_column(String(40), default="")


class PreferenceModel(Base):
    __tablename__ = "preferences"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    display_name: Mapped[str] = mapped_column(String(80), default="本机用户")
    default_view: Mapped[str] = mapped_column(String(20), default="map")
    export_format: Mapped[str] = mapped_column(String(20), default="markdown")
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ModelCallModel(Base):
    __tablename__ = "model_calls"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    task_id: Mapped[str] = mapped_column(String(40), index=True)
    capability: Mapped[str] = mapped_column(String(20), nullable=False)
    request_json: Mapped[str] = mapped_column(Text, default="{}")
    response_json: Mapped[str] = mapped_column(Text, default="{}")
    error: Mapped[str] = mapped_column(Text, default="")
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


def make_engine(db_url: str) -> Engine:
    options: dict[str, Any] = {"future": True}
    if db_url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False, "timeout": 20}
        if db_url in {"sqlite://", "sqlite:///:memory:"}:
            options["poolclass"] = StaticPool
    return create_engine(db_url, **options)


class SqlStore:
    def __init__(self, session_factory: sessionmaker) -> None:
        self.sf = session_factory

    # -- repositories and snapshots -------------------------------------
    def create_repository(
        self, name: str, root_path: str, snapshot: Snapshot, sources: dict[str, str]
    ) -> tuple[RepositoryRecord, SnapshotRecord]:
        now = utc_now()
        repo = RepositoryModel(id=new_id("repo"), name=name.strip()[:200] or root_path, root_path=root_path,
                               created_at=now, updated_at=now)
        snap = SnapshotModel(
            id=new_id("snap"), repository_id=repo.id, label=f"Snapshot {now[:16].replace('T', ' ')}",
            created_at=now, module_count=len(snapshot.modules), edge_count=len(snapshot.edges),
            file_count=len(snapshot.modules), skipped_json=json.dumps(list(snapshot.skipped), ensure_ascii=False),
            unresolved_json=json.dumps(list(snapshot.unresolved_imports), ensure_ascii=False),
        )
        with self.sf.begin() as session:
            session.add(repo)
            session.add(snap)
            for module in snapshot.modules:
                session.add(FileVersionModel(
                    id=new_id("file"), snapshot_id=snap.id, path=module.path, module_name=module.name,
                    sha256=module.sha256, text=sources.get(module.path, ""),
                    is_package=module.is_package,
                    symbols_json=json.dumps([s.__dict__ for s in module.symbols], ensure_ascii=False),
                    imports_json=json.dumps([i.__dict__ for i in module.imports], ensure_ascii=False),
                    error=module.error, line_count=sources.get(module.path, "").count("\n") + 1,
                ))
            for edge in snapshot.edges:
                session.add(EdgeModel(id=new_id("edge"), snapshot_id=snap.id, source_path=edge.source,
                                      target_path=edge.target, line=edge.line))
        return self._repo(repo, 1, snap.id, snap.created_at), self._snapshot(snap, repo.name)

    def list_repositories(self) -> list[RepositoryRecord]:
        with self.sf() as session:
            repos = session.scalars(select(RepositoryModel).order_by(RepositoryModel.updated_at.desc())).all()
            result = []
            for repo in repos:
                latest = session.scalars(select(SnapshotModel).where(SnapshotModel.repository_id == repo.id)
                                         .order_by(SnapshotModel.created_at.desc())).first()
                count = session.scalar(select(func.count()).select_from(SnapshotModel)
                                       .where(SnapshotModel.repository_id == repo.id)) or 0
                result.append(self._repo(repo, count, latest.id if latest else "", latest.created_at if latest else ""))
            return result

    def get_repository(self, repository_id: str) -> RepositoryRecord | None:
        with self.sf() as session:
            repo = session.get(RepositoryModel, repository_id)
            if not repo:
                return None
            latest = session.scalars(select(SnapshotModel).where(SnapshotModel.repository_id == repo.id)
                                     .order_by(SnapshotModel.created_at.desc())).first()
            count = session.scalar(select(func.count()).select_from(SnapshotModel)
                                   .where(SnapshotModel.repository_id == repo.id)) or 0
            return self._repo(repo, count, latest.id if latest else "", latest.created_at if latest else "")

    def latest_snapshot(self, repository_id: str) -> SnapshotRecord | None:
        with self.sf() as session:
            row = session.scalars(select(SnapshotModel).where(SnapshotModel.repository_id == repository_id)
                                  .order_by(SnapshotModel.created_at.desc())).first()
            if not row:
                return None
            repo = session.get(RepositoryModel, repository_id)
            return self._snapshot(row, repo.name if repo else "")

    def list_snapshots(self, repository_id: str) -> list[SnapshotRecord]:
        with self.sf() as session:
            repo = session.get(RepositoryModel, repository_id)
            rows = session.scalars(select(SnapshotModel).where(SnapshotModel.repository_id == repository_id)
                                   .order_by(SnapshotModel.created_at.desc())).all()
            return [self._snapshot(r, repo.name if repo else "") for r in rows]

    def get_snapshot(self, snapshot_id: str) -> SnapshotRecord | None:
        with self.sf() as session:
            row = session.get(SnapshotModel, snapshot_id)
            if not row:
                return None
            repo = session.get(RepositoryModel, row.repository_id)
            return self._snapshot(row, repo.name if repo else "")

    def list_files(self, snapshot_id: str) -> list[FileRecord]:
        with self.sf() as session:
            rows = session.scalars(select(FileVersionModel).where(FileVersionModel.snapshot_id == snapshot_id)
                                   .order_by(FileVersionModel.path)).all()
            return [self._file(r) for r in rows]

    def get_file(self, snapshot_id: str, file_id: str) -> FileRecord | None:
        with self.sf() as session:
            row = session.get(FileVersionModel, file_id)
            if not row or row.snapshot_id != snapshot_id:
                return None
            return self._file(row)

    def list_edges(self, snapshot_id: str) -> list[EdgeRecord]:
        with self.sf() as session:
            rows = session.scalars(select(EdgeModel).where(EdgeModel.snapshot_id == snapshot_id)
                                   .order_by(EdgeModel.source_path, EdgeModel.target_path, EdgeModel.line)).all()
            return [EdgeRecord(r.source_path, r.target_path, r.line, r.evidence_kind) for r in rows]

    # -- preferences and model config -----------------------------------
    def save_preferences(self, display_name: str, default_view: str, export_format: str) -> PreferenceRecord:
        with self.sf.begin() as session:
            row = session.get(PreferenceModel, 1)
            if not row:
                row = PreferenceModel(id=1, updated_at=utc_now())
                session.add(row)
            row.display_name = display_name.strip()[:80] or "本机用户"
            row.default_view = default_view if default_view in {"map", "list"} else "map"
            row.export_format = export_format if export_format in {"markdown", "json"} else "markdown"
            row.updated_at = utc_now()
        return self.get_preferences()

    def get_preferences(self) -> PreferenceRecord:
        with self.sf() as session:
            row = session.get(PreferenceModel, 1)
            if not row:
                return PreferenceRecord("本机用户", "map", "markdown", "")
            return PreferenceRecord(row.display_name, row.default_view, row.export_format, row.updated_at)

    def save_ai_config(self, base_url: str, model: str, encrypted_key: str, key_hint: str) -> AIConfigRecord:
        with self.sf.begin() as session:
            row = session.get(AIConfigModel, "local")
            if not row:
                row = AIConfigModel(id="local", updated_at=utc_now())
                session.add(row)
            row.base_url = base_url.strip().rstrip("/")
            row.model = model.strip()[:160]
            if encrypted_key:
                row.encrypted_key = encrypted_key
                row.key_hint = key_hint
                row.verified_at = ""
            row.updated_at = utc_now()
        config = self.get_ai_config()
        assert config is not None
        return config

    def get_ai_config(self) -> AIConfigRecord | None:
        with self.sf() as session:
            row = session.get(AIConfigModel, "local")
            if not row:
                return None
            return AIConfigRecord(row.base_url, row.model, row.encrypted_key, row.key_hint, row.verified_at, row.updated_at)

    def mark_ai_verified(self) -> None:
        with self.sf.begin() as session:
            row = session.get(AIConfigModel, "local")
            if row:
                row.verified_at = utc_now()

    def delete_ai_key(self) -> None:
        with self.sf.begin() as session:
            row = session.get(AIConfigModel, "local")
            if row:
                row.encrypted_key = ""
                row.key_hint = ""
                row.verified_at = ""

    # -- confirmations and tasks ----------------------------------------
    def create_confirmation(self, goal: str, snapshot_id: str, scope: tuple[str, ...], fingerprint: str,
                            expires_at: float, task_id: str = "") -> ConfirmationRecord:
        record = ConfirmationModel(id=new_id("confirm"), goal=goal, snapshot_id=snapshot_id,
                                   scope_json=json.dumps(list(scope)), config_fingerprint=fingerprint,
                                   expires_at=expires_at, used=False, task_id=task_id)
        with self.sf.begin() as session:
            session.add(record)
        return ConfirmationRecord(record.id, goal, snapshot_id, scope, fingerprint, expires_at, False, task_id)

    def get_confirmation(self, confirmation_id: str) -> ConfirmationRecord | None:
        with self.sf() as session:
            row = session.get(ConfirmationModel, confirmation_id)
            if not row:
                return None
            return ConfirmationRecord(row.id, row.goal, row.snapshot_id, tuple(json.loads(row.scope_json)),
                                      row.config_fingerprint, row.expires_at, row.used, row.task_id or "")

    def consume_confirmation(self, confirmation_id: str) -> bool:
        with self.sf.begin() as session:
            result = session.execute(update(ConfirmationModel)
                                     .where(ConfirmationModel.id == confirmation_id, ConfirmationModel.used.is_(False))
                                     .values(used=True))
            return result.rowcount == 1

    def create_task(self, snapshot_id: str, goal: str, scope: tuple[str, ...], max_attempts: int,
                    config_fingerprint: str = "", deadline_at: float = 0.0) -> TaskRecord:
        now = utc_now()
        row = TaskModel(id=new_id("task"), snapshot_id=snapshot_id, goal=goal, scope_json=json.dumps(list(scope)),
                        status="queued", step="queued", attempts=0, max_attempts=max_attempts,
                        config_fingerprint=config_fingerprint, model_attempts=0, model_successes=0,
                        deadline_at=deadline_at, created_at=now, updated_at=now, checkpoint_json="{}")
        with self.sf.begin() as session:
            session.add(row)
        return self._task(row)

    def get_task(self, task_id: str) -> TaskRecord | None:
        with self.sf() as session:
            row = session.get(TaskModel, task_id)
            return self._task(row) if row else None

    def list_tasks(self, snapshot_id: str = "") -> list[TaskRecord]:
        with self.sf() as session:
            statement = select(TaskModel).order_by(TaskModel.created_at.desc())
            if snapshot_id:
                statement = statement.where(TaskModel.snapshot_id == snapshot_id)
            return [self._task(r) for r in session.scalars(statement).all()]

    def acquire_task(self, task_id: str, owner: str, now: float, until: float,
                     deadline_at: float = 0.0) -> bool:
        values = {"lease_owner": owner, "lease_until": until, "attempts": TaskModel.attempts + 1,
                  "status": "running", "error": "", "updated_at": utc_now()}
        if deadline_at > 0:
            values["deadline_at"] = deadline_at
        with self.sf.begin() as session:
            result = session.execute(
                update(TaskModel)
                .where(
                    TaskModel.id == task_id,
                    TaskModel.cancel_requested.is_(False),
                    TaskModel.attempts < TaskModel.max_attempts,
                    TaskModel.status.in_(("queued", "failed", "paused", "running")),
                    (TaskModel.lease_owner == "") | (TaskModel.lease_until < now),
                )
                .values(**values)
            )
            return result.rowcount == 1

    def task_cancelled(self, task_id: str) -> bool:
        with self.sf() as session:
            row = session.get(TaskModel, task_id)
            return bool(row and (row.cancel_requested or row.status == "cancelled"))

    def save_checkpoint(self, task_id: str, owner: str, step: str, checkpoint: dict) -> None:
        with self.sf.begin() as session:
            result = session.execute(update(TaskModel).where(TaskModel.id == task_id, TaskModel.lease_owner == owner)
                                     .values(step=step, checkpoint_json=json.dumps(checkpoint, ensure_ascii=False),
                                             updated_at=utc_now()))
            if result.rowcount != 1:
                raise RevisionConflict("任务租约已失效，检查点未写入")

    def holds_lease(self, task_id: str, owner: str, now: float) -> bool:
        with self.sf() as session:
            row = session.get(TaskModel, task_id)
            return bool(row and row.lease_owner == owner and row.lease_until >= now and row.status == "running")

    def renew_lease(self, task_id: str, owner: str, now: float, until: float) -> bool:
        with self.sf.begin() as session:
            result = session.execute(
                update(TaskModel)
                .where(TaskModel.id == task_id, TaskModel.lease_owner == owner,
                       TaskModel.status == "running", TaskModel.lease_until >= now,
                       TaskModel.cancel_requested.is_(False))
                .values(lease_until=until, updated_at=utc_now())
            )
            return result.rowcount == 1

    def reserve_model_attempt(self, task_id: str, owner: str, now: float, max_calls: int) -> bool:
        with self.sf.begin() as session:
            result = session.execute(
                update(TaskModel)
                .where(
                    TaskModel.id == task_id,
                    TaskModel.lease_owner == owner,
                    TaskModel.status == "running",
                    TaskModel.cancel_requested.is_(False),
                    TaskModel.lease_until >= now,
                    TaskModel.model_attempts < max_calls,
                    or_(TaskModel.deadline_at == 0, TaskModel.deadline_at > now),
                )
                .values(model_attempts=TaskModel.model_attempts + 1, updated_at=utc_now())
            )
            return result.rowcount == 1

    def mark_model_success(self, task_id: str, owner: str) -> None:
        with self.sf.begin() as session:
            session.execute(
                update(TaskModel)
                .where(TaskModel.id == task_id, TaskModel.lease_owner == owner, TaskModel.status == "running")
                .values(model_successes=TaskModel.model_successes + 1, updated_at=utc_now())
            )

    def pause_for_config(self, task_id: str, owner: str, checkpoint: dict, message: str) -> None:
        with self.sf.begin() as session:
            session.execute(
                update(TaskModel)
                .where(TaskModel.id == task_id, TaskModel.lease_owner == owner, TaskModel.status == "running")
                .values(status="awaiting_confirmation", step="awaiting_confirmation",
                        checkpoint_json=json.dumps(checkpoint, ensure_ascii=False), error=message[:2000],
                        lease_owner="", lease_until=0.0, updated_at=utc_now())
            )

    def requeue_after_confirmation(self, task_id: str, fingerprint: str, deadline_at: float) -> bool:
        with self.sf.begin() as session:
            result = session.execute(
                update(TaskModel)
                .where(TaskModel.id == task_id,
                       TaskModel.status.in_(("awaiting_confirmation", "failed", "paused")),
                       TaskModel.cancel_requested.is_(False))
                .values(status="queued", step="queued", config_fingerprint=fingerprint,
                        deadline_at=deadline_at, error="", lease_owner="", lease_until=0.0,
                        updated_at=utc_now())
            )
            return result.rowcount == 1

    def fail_task(self, task_id: str, owner: str, error: str) -> None:
        with self.sf.begin() as session:
            session.execute(update(TaskModel).where(TaskModel.id == task_id, TaskModel.lease_owner == owner)
                            .values(status="failed", step="failed", error=error[:2000], lease_owner="",
                                    lease_until=0.0, updated_at=utc_now()))

    def cancel_task(self, task_id: str) -> None:
        with self.sf.begin() as session:
            session.execute(update(TaskModel).where(TaskModel.id == task_id)
                            .values(status="cancelled", cancel_requested=True, lease_owner="", lease_until=0.0,
                                    updated_at=utc_now()))

    def request_cancel(self, task_id: str) -> None:
        with self.sf.begin() as session:
            row = session.get(TaskModel, task_id)
            if not row:
                return
            if row.status in {"queued", "failed", "paused", "awaiting_confirmation"}:
                row.status = "cancelled"
                row.cancel_requested = True
            elif row.status in {"running", "cancel_requested"}:
                row.status = "cancel_requested"
                row.cancel_requested = True
            row.updated_at = utc_now()

    def prepare_resume(self, task_id: str, now: float | None = None, deadline_at: float = 0.0) -> bool:
        now = time.time() if now is None else now
        values = {"status": "queued", "cancel_requested": False, "lease_owner": "", "lease_until": 0.0,
                  "error": "", "updated_at": utc_now()}
        if deadline_at > 0:
            values["deadline_at"] = deadline_at
        with self.sf.begin() as session:
            result = session.execute(
                update(TaskModel)
                .where(
                    TaskModel.id == task_id,
                    TaskModel.attempts < TaskModel.max_attempts,
                    or_(
                        and_(TaskModel.status.in_(("failed", "paused")), TaskModel.cancel_requested.is_(False)),
                        and_(TaskModel.status == "running", TaskModel.lease_until < now,
                             TaskModel.cancel_requested.is_(False)),
                    ),
                )
                .values(**values)
            )
            return result.rowcount == 1

    def complete_task(self, task_id: str, owner: str, guide_id: str) -> None:
        with self.sf.begin() as session:
            row = session.get(TaskModel, task_id)
            if not row:
                return
            if row.status == "completed" and row.result_guide_id == guide_id:
                return
            if row.lease_owner != owner and row.status != "completed":
                return
            row.status = "completed"
            row.step = "completed"
            row.result_guide_id = guide_id
            row.lease_owner = ""
            row.lease_until = 0.0
            row.updated_at = utc_now()

    def record_model_call(self, task_id: str, capability: str, request: dict, response: dict, duration_ms: int,
                          error: str = "", success: bool = True) -> None:
        with self.sf.begin() as session:
            session.add(ModelCallModel(id=new_id("call"), task_id=task_id, capability=capability,
                                       request_json=json.dumps(request, ensure_ascii=False, default=str),
                                       response_json=json.dumps(response, ensure_ascii=False, default=str),
                                       error=error[:2000], success=success,
                                       duration_ms=duration_ms, created_at=utc_now()))

    def count_model_calls(self, task_id: str) -> int:
        with self.sf() as session:
            return int(session.scalar(select(func.count()).select_from(ModelCallModel)
                                      .where(ModelCallModel.task_id == task_id)) or 0)

    # -- guides ----------------------------------------------------------
    def create_guide(self, snapshot_id: str, task_id: str, title: str, goal: str,
                     sections: list[dict], status: str = "draft") -> GuideRecord:
        now = utc_now()
        guide = GuideModel(id=new_id("guide"), snapshot_id=snapshot_id, task_id=task_id or None,
                           title=title[:240], goal=goal, status=status, current_revision=1,
                           created_at=now, updated_at=now)
        revision = GuideRevisionModel(id=new_id("rev"), guide_id=guide.id, revision=1,
                                      sections_json=json.dumps(sections, ensure_ascii=False), created_at=now)
        with self.sf.begin() as session:
            existing = session.scalars(select(GuideModel).where(GuideModel.task_id == task_id)).first() if task_id else None
            if existing:
                return self._guide(existing, json.loads(session.scalars(
                    select(GuideRevisionModel.sections_json).where(
                        GuideRevisionModel.guide_id == existing.id,
                        GuideRevisionModel.revision == existing.current_revision,
                    )).first() or "[]"))
            session.add(guide)
            session.add(revision)
        return self._guide(guide, sections)

    def get_guide(self, guide_id: str) -> GuideRecord | None:
        with self.sf() as session:
            row = session.get(GuideModel, guide_id)
            if not row:
                return None
            sections_json = session.scalars(select(GuideRevisionModel.sections_json).where(
                GuideRevisionModel.guide_id == row.id,
                GuideRevisionModel.revision == row.current_revision,
            )).first()
            return self._guide(row, json.loads(sections_json or "[]"))

    def get_guide_for_task(self, task_id: str) -> GuideRecord | None:
        with self.sf() as session:
            row = session.scalars(select(GuideModel).where(GuideModel.task_id == task_id)).first()
            return self._guide(row, []) if row else None

    def list_guides(self, snapshot_id: str = "") -> list[GuideRecord]:
        with self.sf() as session:
            statement = select(GuideModel).order_by(GuideModel.updated_at.desc())
            if snapshot_id:
                statement = statement.where(GuideModel.snapshot_id == snapshot_id)
            return [self._guide(r, []) for r in session.scalars(statement).all()]

    def save_guide_revision(self, guide_id: str, sections: list[dict], expected_revision: int,
                            title: str, status: str) -> GuideRecord:
        now = utc_now()
        with self.sf.begin() as session:
            row = session.get(GuideModel, guide_id)
            if not row:
                raise NotFound("Guide no longer exists")
            result = session.execute(
                update(GuideModel)
                .where(GuideModel.id == guide_id, GuideModel.current_revision == expected_revision)
                .values(current_revision=expected_revision + 1, title=title[:240], status=status,
                        updated_at=now)
            )
            if result.rowcount != 1:
                raise RevisionConflict("指南已被另一版本更新，请比较后重新保存")
            session.add(GuideRevisionModel(id=new_id("rev"), guide_id=guide_id,
                                           revision=expected_revision + 1,
                                           sections_json=json.dumps(sections, ensure_ascii=False),
                                           created_at=now))
        saved = self.get_guide(guide_id)
        assert saved is not None
        return saved

    # -- conversions -----------------------------------------------------
    @staticmethod
    def _repo(row: RepositoryModel, count: int, snap_id: str, snap_at: str) -> RepositoryRecord:
        return RepositoryRecord(row.id, row.name, row.root_path, row.created_at, count, snap_id, snap_at)

    @staticmethod
    def _snapshot(row: SnapshotModel, repo_name: str) -> SnapshotRecord:
        return SnapshotRecord(row.id, row.repository_id, repo_name, row.label, row.created_at,
                              row.module_count, row.edge_count, row.file_count)

    @staticmethod
    def _file(row: FileVersionModel) -> FileRecord:
        return FileRecord(row.id, row.snapshot_id, row.path, row.module_name, row.sha256, row.text,
                          row.is_package, tuple(json.loads(row.symbols_json)), tuple(json.loads(row.imports_json)),
                          row.error, row.line_count)

    @staticmethod
    def _task(row: TaskModel) -> TaskRecord:
        return TaskRecord(row.id, row.snapshot_id, row.goal, tuple(json.loads(row.scope_json)), row.status,
                          row.step, row.attempts, row.max_attempts, row.config_fingerprint or "",
                          row.model_attempts or 0, row.model_successes or 0, row.deadline_at or 0.0,
                          row.lease_owner, row.lease_until, row.cancel_requested,
                          json.loads(row.checkpoint_json or "{}"), row.result_guide_id,
                          row.error, row.created_at, row.updated_at)

    @staticmethod
    def _guide(row: GuideModel, sections: list[dict]) -> GuideRecord:
        return GuideRecord(row.id, row.snapshot_id, row.task_id or "", row.title, row.goal, row.status,
                           row.current_revision, row.created_at, row.updated_at, tuple(sections))
