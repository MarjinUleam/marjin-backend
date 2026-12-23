"""requiere_documentos y requiere_comprobante en tareas frecuentes

Para trámites chicos y repetitivos (ej. "Retiro" a $0.50) donde no tiene
sentido pedir un documento adjunto ni un comprobante de pago — se cuadran
con el conteo físico de Caja al final del día, no uno por uno. Default
True en los dos: toda plantilla existente sigue exigiendo lo mismo que hoy.

Revision ID: c4d7e8f29b51
Revises: b8e3f06c1a97
Create Date: 2026-10-08 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c4d7e8f29b51'
down_revision = 'b8e3f06c1a97'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('categoria_tareas', sa.Column('requiere_documentos', sa.Boolean(), nullable=False, server_default='true'))
    op.add_column('categoria_tareas', sa.Column('requiere_comprobante', sa.Boolean(), nullable=False, server_default='true'))


def downgrade() -> None:
    op.drop_column('categoria_tareas', 'requiere_comprobante')
    op.drop_column('categoria_tareas', 'requiere_documentos')
