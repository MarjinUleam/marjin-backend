"""requiere_confirmar_movimiento en tareas frecuentes

Solo aplica a retiro/depósito: si una tarea frecuente lo marca como no
necesario, el movimiento bancario (Caja <-> banco) de una tarea propia ya
completada queda registrado solo, igual que el cobro del servicio. Default
True: toda plantilla existente sigue exigiendo el "Registrar movimiento" a
mano, como hoy.

Revision ID: d6a1f3e8c742
Revises: c4d7e8f29b51
Create Date: 2026-10-09 09:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'd6a1f3e8c742'
down_revision = 'c4d7e8f29b51'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('categoria_tareas', sa.Column('requiere_confirmar_movimiento', sa.Boolean(), nullable=False, server_default='true'))


def downgrade() -> None:
    op.drop_column('categoria_tareas', 'requiere_confirmar_movimiento')
