"""agregar codigo fijo a roles

Revision ID: 24291f5ea2d7
Revises: 134cc03b2fe1
Create Date: 2026-08-28 19:50:14.497794

"""
from alembic import op
import sqlalchemy as sa


revision = '24291f5ea2d7'
down_revision = '134cc03b2fe1'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # nullable=True primero: hay filas existentes (los 3 roles ya seedeados)
    # y todavía no tienen valor en esta columna nueva.
    op.add_column('roles', sa.Column('codigo', sa.String(length=50), nullable=True))

    # Backfill: hoy `nombre` ya contiene exactamente "gerente"/"administrador"/
    # "trabajador" (nunca se ha usado para mostrar una etiqueta personalizada),
    # así que es la fuente correcta para poblar el código fijo una sola vez.
    # De aquí en adelante `codigo` nunca se vuelve a tocar aunque `nombre` cambie.
    op.execute("UPDATE roles SET codigo = nombre")

    op.alter_column('roles', 'codigo', nullable=False)
    op.create_unique_constraint('uq_roles_codigo', 'roles', ['codigo'])


def downgrade() -> None:
    op.drop_constraint('uq_roles_codigo', 'roles', type_='unique')
    op.drop_column('roles', 'codigo')
