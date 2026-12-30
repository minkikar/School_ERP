"""let the platform console show the migration version

Revision ID: 0003
Revises: 0002
"""

from alembic import op

from app.core.rls import secure

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    secure(op.get_bind())


def downgrade() -> None:
    op.execute("REVOKE SELECT ON alembic_version FROM satrika_platform")
