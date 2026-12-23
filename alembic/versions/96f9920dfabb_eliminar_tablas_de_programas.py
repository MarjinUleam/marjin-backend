"""eliminar tablas de programas

Revision ID: 96f9920dfabb
Revises: 4461d031c23f
Create Date: 2026-09-13 17:12:53.986068

"""
from alembic import op
import sqlalchemy as sa


revision = '96f9920dfabb'
down_revision = '4461d031c23f'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # programa_autorizaciones tiene FK a programas: hay que dropearla primero
    # (el orden autogenerado por Alembic venía al revés y falla con
    # "cannot drop table programas because other objects depend on it").
    op.drop_index('ix_programa_autorizaciones_id', table_name='programa_autorizaciones')
    op.drop_index('ix_programa_autorizaciones_programa_id', table_name='programa_autorizaciones')
    op.drop_index('ix_programa_autorizaciones_usuario_id', table_name='programa_autorizaciones')
    op.drop_table('programa_autorizaciones')
    op.drop_index('ix_programas_id', table_name='programas')
    op.drop_table('programas')


def downgrade() -> None:
    # programas debe existir antes de crear programa_autorizaciones (que le
    # apunta con una FK) — mismo motivo que arriba, en orden inverso.
    op.create_table('programas',
    sa.Column('id', sa.INTEGER(), autoincrement=True, nullable=False),
    sa.Column('nombre', sa.VARCHAR(length=100), autoincrement=False, nullable=False),
    sa.Column('comando', sa.VARCHAR(length=500), autoincrement=False, nullable=False),
    sa.Column('icono', sa.VARCHAR(length=50), autoincrement=False, nullable=True),
    sa.Column('activo', sa.BOOLEAN(), autoincrement=False, nullable=False),
    sa.PrimaryKeyConstraint('id', name='programas_pkey'),
    sa.UniqueConstraint('nombre', name='programas_nombre_key')
    )
    op.create_index('ix_programas_id', 'programas', ['id'], unique=False)
    op.create_table('programa_autorizaciones',
    sa.Column('id', sa.INTEGER(), autoincrement=True, nullable=False),
    sa.Column('programa_id', sa.INTEGER(), autoincrement=False, nullable=False),
    sa.Column('usuario_id', sa.INTEGER(), autoincrement=False, nullable=False),
    sa.ForeignKeyConstraint(['programa_id'], ['programas.id'], name='programa_autorizaciones_programa_id_fkey'),
    sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], name='programa_autorizaciones_usuario_id_fkey'),
    sa.PrimaryKeyConstraint('id', name='programa_autorizaciones_pkey'),
    sa.UniqueConstraint('programa_id', 'usuario_id', name='uq_programa_usuario')
    )
    op.create_index('ix_programa_autorizaciones_usuario_id', 'programa_autorizaciones', ['usuario_id'], unique=False)
    op.create_index('ix_programa_autorizaciones_programa_id', 'programa_autorizaciones', ['programa_id'], unique=False)
    op.create_index('ix_programa_autorizaciones_id', 'programa_autorizaciones', ['id'], unique=False)
