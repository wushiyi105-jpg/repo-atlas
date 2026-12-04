"""Bind tasks to confirmed model config and persist model budgets."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_confirm_budget"
down_revision = "0001_repo_atlas"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("exploration_tasks") as batch:
        batch.add_column(sa.Column("config_fingerprint", sa.String(64), nullable=False, server_default=""))
        batch.add_column(sa.Column("model_attempts", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("model_successes", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("deadline_at", sa.Float(), nullable=False, server_default="0"))
    with op.batch_alter_table("confirmations") as batch:
        batch.add_column(sa.Column("task_id", sa.String(40), nullable=False, server_default=""))
    with op.batch_alter_table("model_calls") as batch:
        batch.add_column(sa.Column("error", sa.Text(), nullable=False, server_default=""))
        batch.add_column(sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    with op.batch_alter_table("model_calls") as batch:
        batch.drop_column("success")
        batch.drop_column("error")
    with op.batch_alter_table("confirmations") as batch:
        batch.drop_column("task_id")
    with op.batch_alter_table("exploration_tasks") as batch:
        batch.drop_column("deadline_at")
        batch.drop_column("model_successes")
        batch.drop_column("model_attempts")
        batch.drop_column("config_fingerprint")
