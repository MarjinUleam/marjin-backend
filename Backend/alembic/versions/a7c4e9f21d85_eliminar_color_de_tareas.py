"""eliminar color de tareas

Se quitó la marca de color con la que cualquiera podía etiquetar una tarea a
su gusto: la dueña de la empresa pidió pantallas más simples, y era una
tarjeta/selector más sin un dato de negocio real detrás (nunca quedaba
registrado en el historial). La trazabilidad de verdad sigue intacta
(comentarios, historial de estados).

Revision ID: a7c4e9f21d85
Revises: f1a9c7e4b263
Create Date: 2026-09-30 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'a7c4e9f21d85'
down_revision = 'f1a9c7e4b263'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column('tareas', 'color')


def downgrade() -> None:
    op.add_column('tareas', sa.Column('color', sa.String(length=20), nullable=True))
