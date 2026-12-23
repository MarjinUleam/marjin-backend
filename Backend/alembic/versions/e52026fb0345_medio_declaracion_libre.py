"""Ampliar el medio de declaración para admitir texto libre."""
from alembic import op
import sqlalchemy as sa

revision = "e52026fb0345"
down_revision = "d42026eaf234"
branch_labels = None
depends_on = None


def upgrade():
    for tabla in ("clientes", "tareas"):
        with op.batch_alter_table(tabla) as batch:
            batch.alter_column("medio_declaracion", existing_type=sa.String(20),
                               type_=sa.String(150), existing_nullable=True)


def downgrade():
    # PostgreSQL rechaza reducir la columna si existen textos de más de
    # veinte caracteres; nunca se truncan los medios históricos.
    for tabla in ("tareas", "clientes"):
        with op.batch_alter_table(tabla) as batch:
            batch.alter_column("medio_declaracion", existing_type=sa.String(150),
                               type_=sa.String(20), existing_nullable=True)
