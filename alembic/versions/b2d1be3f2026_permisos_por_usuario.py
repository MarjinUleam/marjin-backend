"""Permisos otorgados a cada usuario."""
from alembic import op
import sqlalchemy as sa

revision = "b2d1be3f2026"
down_revision = "a1c0ad2e2026"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("usuarios", sa.Column("permisos", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))


def downgrade():
    op.drop_column("usuarios", "permisos")
