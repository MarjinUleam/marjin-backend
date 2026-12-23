"""Atención, antecedentes y cobros mensuales del cliente."""
from alembic import op
import sqlalchemy as sa

revision = "d42026eaf234"
down_revision = "c32026d9e123"
branch_labels = None
depends_on = None


def upgrade():
    for column in [sa.Column("inicio_servicio", sa.Date()), sa.Column("dia_atencion", sa.Integer()),
                   sa.Column("tarifa_mensual", sa.Numeric(12, 2)), sa.Column("periodicidad_iva", sa.String(20))]:
        op.add_column("clientes", column)
    op.create_table("notas_cliente", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cliente_id", sa.Integer(), sa.ForeignKey("clientes.id"), nullable=False),
        sa.Column("autor_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("contenido", sa.Text(), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_notas_cliente_cliente_id", "notas_cliente", ["cliente_id"])
    op.create_table("cargos_mensuales", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cliente_id", sa.Integer(), sa.ForeignKey("clientes.id"), nullable=False),
        sa.Column("anio", sa.Integer(), nullable=False), sa.Column("mes", sa.Integer(), nullable=False),
        sa.Column("monto", sa.Numeric(12, 2), nullable=False),
        sa.UniqueConstraint("cliente_id", "anio", "mes", name="uq_cargo_cliente_periodo"))
    op.create_index("ix_cargos_mensuales_cliente_id", "cargos_mensuales", ["cliente_id"])
    op.create_table("recibos_mensuales", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cargo_id", sa.Integer(), sa.ForeignKey("cargos_mensuales.id"), nullable=False),
        sa.Column("movimiento_id", sa.Integer(), sa.ForeignKey("movimientos_dinero.id"), nullable=False, unique=True),
        sa.Column("solicitud_id", sa.String(36), nullable=False, unique=True))
    op.create_index("ix_recibos_mensuales_cargo_id", "recibos_mensuales", ["cargo_id"])


def downgrade():
    for table in ("recibos_mensuales", "cargos_mensuales", "notas_cliente"):
        op.drop_table(table)
    for column in ("periodicidad_iva", "tarifa_mensual", "dia_atencion", "inicio_servicio"):
        op.drop_column("clientes", column)
