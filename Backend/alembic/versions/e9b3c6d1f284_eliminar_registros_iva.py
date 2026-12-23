"""eliminar registros_iva (registro de comprobantes de IVA por tarea)

Se quitó la función de anotar facturas de venta y compra dentro de una
declaración: la empresa no la usa. La tabla estaba vacía al eliminarla; el
downgrade la recrea igual que la migración 96af7ab87d56 (sin datos).

Revision ID: e9b3c6d1f284
Revises: c3d8f1a75e42
Create Date: 2026-09-19 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'e9b3c6d1f284'
down_revision = 'c3d8f1a75e42'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index(op.f('ix_registros_iva_tarea_id'), table_name='registros_iva')
    op.drop_index(op.f('ix_registros_iva_id'), table_name='registros_iva')
    op.drop_table('registros_iva')


def downgrade() -> None:
    op.create_table('registros_iva',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tarea_id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.String(length=10), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('contraparte', sa.String(length=200), nullable=False),
    sa.Column('ruc_contraparte', sa.String(length=20), nullable=True),
    sa.Column('numero_comprobante', sa.String(length=50), nullable=True),
    sa.Column('subtotal', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('iva', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('creado_por_id', sa.Integer(), nullable=False),
    sa.Column('fecha_creacion', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.ForeignKeyConstraint(['creado_por_id'], ['usuarios.id'], ),
    sa.ForeignKeyConstraint(['tarea_id'], ['tareas.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_registros_iva_id'), 'registros_iva', ['id'], unique=False)
    op.create_index(op.f('ix_registros_iva_tarea_id'), 'registros_iva', ['tarea_id'], unique=False)
