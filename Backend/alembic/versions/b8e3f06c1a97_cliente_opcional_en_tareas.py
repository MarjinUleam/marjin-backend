"""cliente opcional en tareas

Un retiro, un depósito u otra tarea sin cliente registrado (alguien que llega
a hacer una operación suelta, sin facturarle a nadie de la gestoría) ya no
necesita un cliente. Las declaraciones lo siguen exigiendo siempre — se
valida en tarea_service, no en la base.

Revision ID: b8e3f06c1a97
Revises: a7c4e9f21d85
Create Date: 2026-10-07 21:00:00.000000

"""
from alembic import op


revision = 'b8e3f06c1a97'
down_revision = 'a7c4e9f21d85'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column('tareas', 'cliente_id', nullable=True)


def downgrade() -> None:
    op.alter_column('tareas', 'cliente_id', nullable=False)
