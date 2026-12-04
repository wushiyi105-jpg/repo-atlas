"""Create the first Repo Atlas schema from an empty database."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_repo_atlas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "repositories",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("root_path", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "snapshots",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("repository_id", sa.String(40), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("module_count", sa.Integer(), nullable=False),
        sa.Column("edge_count", sa.Integer(), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("skipped_json", sa.Text(), nullable=False),
        sa.Column("unresolved_json", sa.Text(), nullable=False),
    )
    op.create_index("ix_snapshots_repository_id", "snapshots", ["repository_id"])
    op.create_table(
        "file_versions",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("module_name", sa.String(300), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("is_package", sa.Boolean(), nullable=False),
        sa.Column("symbols_json", sa.Text(), nullable=False),
        sa.Column("imports_json", sa.Text(), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("line_count", sa.Integer(), nullable=False),
        sa.UniqueConstraint("snapshot_id", "path", name="uq_file_snapshot_path"),
    )
    op.create_index("ix_file_versions_snapshot_id", "file_versions", ["snapshot_id"])
    op.create_table(
        "module_edges",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_path", sa.Text(), nullable=False),
        sa.Column("target_path", sa.Text(), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("evidence_kind", sa.String(40), nullable=False),
    )
    op.create_index("ix_module_edges_snapshot_id", "module_edges", ["snapshot_id"])
    op.create_index("ix_edge_snapshot_source", "module_edges", ["snapshot_id", "source_path"])
    op.create_table(
        "guides",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("task_id", sa.String(64), nullable=True, unique=True),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("current_revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_guides_snapshot_id", "guides", ["snapshot_id"])
    op.create_table(
        "guide_revisions",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("guide_id", sa.String(40), sa.ForeignKey("guides.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("sections_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("note", sa.String(240), nullable=False),
        sa.UniqueConstraint("guide_id", "revision", name="uq_guide_revision"),
    )
    op.create_index("ix_guide_revisions_guide_id", "guide_revisions", ["guide_id"])
    op.create_table(
        "ai_configs",
        sa.Column("id", sa.String(20), primary_key=True, nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column("model", sa.String(160), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("key_hint", sa.String(40), nullable=False),
        sa.Column("verified_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "exploration_tasks",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("snapshot_id", sa.String(40), sa.ForeignKey("snapshots.id", ondelete="CASCADE"), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("scope_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("step", sa.String(80), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("lease_owner", sa.String(64), nullable=False),
        sa.Column("lease_until", sa.Float(), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("checkpoint_json", sa.Text(), nullable=False),
        sa.Column("result_guide_id", sa.String(40), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_exploration_tasks_snapshot_id", "exploration_tasks", ["snapshot_id"])
    op.create_index("ix_task_status_lease", "exploration_tasks", ["status", "lease_until"])
    op.create_table(
        "confirmations",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("snapshot_id", sa.String(40), nullable=False),
        sa.Column("scope_json", sa.Text(), nullable=False),
        sa.Column("config_fingerprint", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=False),
        sa.Column("used", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "preferences",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("display_name", sa.String(80), nullable=False),
        sa.Column("default_view", sa.String(20), nullable=False),
        sa.Column("export_format", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "model_calls",
        sa.Column("id", sa.String(40), primary_key=True, nullable=False),
        sa.Column("task_id", sa.String(40), nullable=False),
        sa.Column("capability", sa.String(20), nullable=False),
        sa.Column("request_json", sa.Text(), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
    )
    op.create_index("ix_model_calls_task_id", "model_calls", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_model_calls_task_id", table_name="model_calls")
    op.drop_table("model_calls")
    op.drop_table("preferences")
    op.drop_table("confirmations")
    op.drop_index("ix_task_status_lease", table_name="exploration_tasks")
    op.drop_index("ix_exploration_tasks_snapshot_id", table_name="exploration_tasks")
    op.drop_table("exploration_tasks")
    op.drop_table("ai_configs")
    op.drop_index("ix_guide_revisions_guide_id", table_name="guide_revisions")
    op.drop_table("guide_revisions")
    op.drop_index("ix_guides_snapshot_id", table_name="guides")
    op.drop_table("guides")
    op.drop_index("ix_edge_snapshot_source", table_name="module_edges")
    op.drop_index("ix_module_edges_snapshot_id", table_name="module_edges")
    op.drop_table("module_edges")
    op.drop_index("ix_file_versions_snapshot_id", table_name="file_versions")
    op.drop_table("file_versions")
    op.drop_index("ix_snapshots_repository_id", table_name="snapshots")
    op.drop_table("snapshots")
    op.drop_table("repositories")
