"""Control de avances por cliente y mes, colaboradores e historial.

Revision ID: a12026b7c901
Revises: d6a1f3e8c742
"""
from alembic import op
import sqlalchemy as sa

revision = "a12026b7c901"
down_revision = "d6a1f3e8c742"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("avances_mensuales",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cliente_id", sa.Integer(), sa.ForeignKey("clientes.id"), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False), sa.Column("mes", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("pasos", sa.JSON(), nullable=False),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("cliente_id", "anio", "mes", name="uq_avance_cliente_mes"),
        sa.CheckConstraint("mes BETWEEN 1 AND 12", name="ck_avance_mes"),
        sa.CheckConstraint("anio BETWEEN 2000 AND 2100", name="ck_avance_anio"))
    op.create_index("ix_avances_mensuales_cliente_id", "avances_mensuales", ["cliente_id"])
    op.create_table("avance_colaboradores",
        sa.Column("avance_id", sa.Integer(), sa.ForeignKey("avances_mensuales.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id"), primary_key=True))
    op.create_table("historial_avances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("avance_id", sa.Integer(), sa.ForeignKey("avances_mensuales.id", ondelete="CASCADE"), nullable=False),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("accion", sa.String(30), nullable=False), sa.Column("paso", sa.String(40)),
        sa.Column("anterior", sa.JSON()), sa.Column("nuevo", sa.JSON()), sa.Column("detalle", sa.Text(), nullable=False),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_historial_avances_avance_id", "historial_avances", ["avance_id"])


def downgrade():
    op.drop_table("historial_avances")
    op.drop_table("avance_colaboradores")
    op.drop_table("avances_mensuales")
