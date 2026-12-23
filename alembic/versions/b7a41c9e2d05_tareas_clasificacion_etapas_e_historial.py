"""tareas: tipo, clasificacion, color, etapas de declaracion e historial

Revision ID: b7a41c9e2d05
Revises: 16298f0499e0
Create Date: 2026-09-19 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'b7a41c9e2d05'
down_revision = '16298f0499e0'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('clientes', sa.Column('medio_declaracion', sa.String(length=20), nullable=True))

    op.add_column('tareas', sa.Column('tipo', sa.String(length=30), server_default='otro', nullable=False))
    op.add_column('tareas', sa.Column('clasificacion', sa.String(length=20), server_default='otro', nullable=False))
    op.add_column('tareas', sa.Column('color', sa.String(length=20), nullable=True))
    op.add_column('tareas', sa.Column('requisitos_completos_en', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tareas', sa.Column('requisitos_completos_por_id', sa.Integer(), nullable=True))
    op.add_column('tareas', sa.Column('declarado_en', sa.DateTime(timezone=True), nullable=True))
    op.add_column('tareas', sa.Column('declarado_por_id', sa.Integer(), nullable=True))
    op.add_column('tareas', sa.Column('medio_declaracion', sa.String(length=20), nullable=True))
    op.create_index(op.f('ix_tareas_clasificacion'), 'tareas', ['clasificacion'], unique=False)
    op.create_foreign_key(
        'tareas_requisitos_completos_por_id_fkey', 'tareas', 'usuarios', ['requisitos_completos_por_id'], ['id']
    )
    op.create_foreign_key('tareas_declarado_por_id_fkey', 'tareas', 'usuarios', ['declarado_por_id'], ['id'])

    op.create_table('historial_tarea',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tarea_id', sa.Integer(), nullable=False),
    sa.Column('usuario_id', sa.Integer(), nullable=False),
    sa.Column('accion', sa.String(length=30), nullable=False),
    sa.Column('detalle', sa.Text(), nullable=True),
    sa.Column('fecha', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['tarea_id'], ['tareas.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_historial_tarea_id'), 'historial_tarea', ['id'], unique=False)
    op.create_index(op.f('ix_historial_tarea_tarea_id'), 'historial_tarea', ['tarea_id'], unique=False)

    # Datos que ya existen: las tareas nacidas del Calendario SRI son
    # declaraciones tributarias, y las que ya estaban completadas se dan por
    # declaradas (quién las declaró no se sabe: quedó sin registrar).
    op.execute(
        "UPDATE tareas SET tipo = 'declaracion', clasificacion = 'tributario' "
        "WHERE calendario_vencimiento_id IS NOT NULL"
    )
    op.execute(
        "UPDATE tareas SET declarado_en = fecha_completado, medio_declaracion = 'sri' "
        "WHERE tipo = 'declaracion' AND estado = 'completada' AND fecha_completado IS NOT NULL"
    )
    # Que ninguna tarea vieja quede con la trazabilidad en blanco.
    op.execute(
        "INSERT INTO historial_tarea (tarea_id, usuario_id, accion, detalle, fecha) "
        "SELECT id, asignado_por_id, 'creada', 'Creada (registro anterior al historial de tareas)', fecha_asignacion "
        "FROM tareas"
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_historial_tarea_tarea_id'), table_name='historial_tarea')
    op.drop_index(op.f('ix_historial_tarea_id'), table_name='historial_tarea')
    op.drop_table('historial_tarea')

    op.drop_constraint('tareas_declarado_por_id_fkey', 'tareas', type_='foreignkey')
    op.drop_constraint('tareas_requisitos_completos_por_id_fkey', 'tareas', type_='foreignkey')
    op.drop_index(op.f('ix_tareas_clasificacion'), table_name='tareas')
    op.drop_column('tareas', 'medio_declaracion')
    op.drop_column('tareas', 'declarado_por_id')
    op.drop_column('tareas', 'declarado_en')
    op.drop_column('tareas', 'requisitos_completos_por_id')
    op.drop_column('tareas', 'requisitos_completos_en')
    op.drop_column('tareas', 'color')
    op.drop_column('tareas', 'clasificacion')
    op.drop_column('tareas', 'tipo')

    op.drop_column('clientes', 'medio_declaracion')
