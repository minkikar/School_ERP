"""row-level security, grants and append-only tables

Revision ID: 0002
Revises: 0001
"""

from alembic import op

from app.core.rls import secure

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    secure(op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("Removing tenant isolation is not a supported migration")
