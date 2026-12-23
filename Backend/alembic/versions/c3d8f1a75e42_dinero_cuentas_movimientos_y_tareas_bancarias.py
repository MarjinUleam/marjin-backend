"""dinero: cuentas, libro de movimientos y tareas bancarias (retiro/deposito)

Revision ID: c3d8f1a75e42
Revises: b7a41c9e2d05
Create Date: 2026-09-19 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c3d8f1a75e42'
down_revision = 'b7a41c9e2d05'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('cuentas_dinero',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('nombre', sa.String(length=100), nullable=False),
    sa.Column('tipo', sa.String(length=10), nullable=False),
    sa.Column('numero', sa.String(length=50), nullable=True),
    sa.Column('saldo_inicial', sa.Numeric(precision=12, scale=2), server_default='0', nullable=False),
    sa.Column('activa', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('creada_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('nombre')
    )
    op.create_index(op.f('ix_cuentas_dinero_id'), 'cuentas_dinero', ['id'], unique=False)

    op.create_table('movimientos_dinero',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('cuenta_id', sa.Integer(), nullable=False),
    sa.Column('tipo', sa.String(length=10), nullable=False),
    sa.Column('concepto', sa.String(length=20), nullable=False),
    sa.Column('monto', sa.Numeric(precision=12, scale=2), nullable=False),
    sa.Column('fecha', sa.Date(), nullable=False),
    sa.Column('responsable_id', sa.Integer(), nullable=False),
    sa.Column('registrado_por_id', sa.Integer(), nullable=False),
    sa.Column('cliente_id', sa.Integer(), nullable=True),
    sa.Column('tarea_id', sa.Integer(), nullable=True),
    sa.Column('pago_id', sa.Integer(), nullable=True),
    sa.Column('grupo_transferencia', sa.String(length=36), nullable=True),
    sa.Column('observacion', sa.Text(), nullable=True),
    sa.Column('creado_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.Column('anulado', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('anulado_motivo', sa.Text(), nullable=True),
    sa.Column('anulado_por_id', sa.Integer(), nullable=True),
    sa.Column('anulado_en', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['cuenta_id'], ['cuentas_dinero.id']),
    sa.ForeignKeyConstraint(['responsable_id'], ['usuarios.id']),
    sa.ForeignKeyConstraint(['registrado_por_id'], ['usuarios.id']),
    sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id']),
    sa.ForeignKeyConstraint(['tarea_id'], ['tareas.id']),
    sa.ForeignKeyConstraint(['pago_id'], ['pagos.id']),
    sa.ForeignKeyConstraint(['anulado_por_id'], ['usuarios.id']),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_movimientos_dinero_id'), 'movimientos_dinero', ['id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_cuenta_id'), 'movimientos_dinero', ['cuenta_id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_fecha'), 'movimientos_dinero', ['fecha'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_responsable_id'), 'movimientos_dinero', ['responsable_id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_cliente_id'), 'movimientos_dinero', ['cliente_id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_tarea_id'), 'movimientos_dinero', ['tarea_id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_pago_id'), 'movimientos_dinero', ['pago_id'], unique=False)
    op.create_index(op.f('ix_movimientos_dinero_grupo_transferencia'), 'movimientos_dinero', ['grupo_transferencia'], unique=False)

    # Retiros y depósitos: en qué banco y por cuánto (ver Tarea.cuenta_id).
    op.add_column('tareas', sa.Column('cuenta_id', sa.Integer(), nullable=True))
    op.add_column('tareas', sa.Column('monto_operacion', sa.Numeric(precision=12, scale=2), nullable=True))
    op.create_foreign_key('tareas_cuenta_id_fkey', 'tareas', 'cuentas_dinero', ['cuenta_id'], ['id'])

    # Tareas frecuentes con estructura: qué tipo de tarea generan.
    op.add_column('categoria_tareas', sa.Column('tipo', sa.String(length=30), server_default='otro', nullable=False))
    op.add_column('categoria_tareas', sa.Column('clasificacion', sa.String(length=20), nullable=True))

    # Siempre hay una Caja: es el dinero físico, y los bancos (4 en la empresa,
    # con nombre propio) los da de alta el Gerente desde la pantalla de Dinero.
    op.execute("INSERT INTO cuentas_dinero (nombre, tipo, saldo_inicial, activa) VALUES ('Caja', 'caja', 0, true)")


def downgrade() -> None:
    op.drop_column('categoria_tareas', 'clasificacion')
    op.drop_column('categoria_tareas', 'tipo')

    op.drop_constraint('tareas_cuenta_id_fkey', 'tareas', type_='foreignkey')
    op.drop_column('tareas', 'monto_operacion')
    op.drop_column('tareas', 'cuenta_id')

    op.drop_index(op.f('ix_movimientos_dinero_grupo_transferencia'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_pago_id'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_tarea_id'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_cliente_id'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_responsable_id'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_fecha'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_cuenta_id'), table_name='movimientos_dinero')
    op.drop_index(op.f('ix_movimientos_dinero_id'), table_name='movimientos_dinero')
    op.drop_table('movimientos_dinero')

    op.drop_index(op.f('ix_cuentas_dinero_id'), table_name='cuentas_dinero')
    op.drop_table('cuentas_dinero')
