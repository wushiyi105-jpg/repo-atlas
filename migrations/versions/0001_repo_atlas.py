"""Create the first Repo Atlas schema from an empty database."""

from __future__ import annotations

from alembic import op

from repo_atlas.adapters.db import Base

revision = "0001_repo_atlas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The declarative metadata is the single schema source for this first revision.
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    Base.metadata.drop_all(bind=op.get_bind())
