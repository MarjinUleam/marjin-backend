"""Permitir responsabilidad de todo el equipo por cliente."""
from alembic import op
import sqlalchemy as sa

revision = "f62026ac0456"
down_revision = "e52026fb0345"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("clientes", sa.Column("equipo_responsable", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("clientes", "equipo_responsable")
