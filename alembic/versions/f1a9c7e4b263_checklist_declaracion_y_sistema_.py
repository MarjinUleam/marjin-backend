"""checklist de declaración y sistema de facturación del cliente

Agrega los 4 pasos de una declaración de IVA a las tareas (compras subidas,
facturas descargadas, ventas registradas, retenciones — en texto libre, igual
a como las trabajadoras los llevaban en el Excel de la oficina) y el sistema
de facturación del cliente (en qué software factura, dato puramente
informativo, distinto de medio_declaracion).

Revision ID: f1a9c7e4b263
Revises: e9b3c6d1f284
Create Date: 2026-09-29 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'f1a9c7e4b263'
down_revision = 'e9b3c6d1f284'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('tareas', sa.Column('paso_compras_subidas', sa.String(length=150), nullable=True))
    op.add_column('tareas', sa.Column('paso_facturas_descargadas', sa.String(length=150), nullable=True))
    op.add_column('tareas', sa.Column('paso_ventas_registradas', sa.String(length=150), nullable=True))
    op.add_column('tareas', sa.Column('paso_retenciones', sa.String(length=150), nullable=True))
    op.add_column('clientes', sa.Column('sistema_facturacion', sa.String(length=150), nullable=True))


def downgrade() -> None:
    op.drop_column('clientes', 'sistema_facturacion')
    op.drop_column('tareas', 'paso_retenciones')
    op.drop_column('tareas', 'paso_ventas_registradas')
    op.drop_column('tareas', 'paso_facturas_descargadas')
    op.drop_column('tareas', 'paso_compras_subidas')
