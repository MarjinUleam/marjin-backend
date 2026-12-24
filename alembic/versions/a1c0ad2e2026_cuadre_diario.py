"""Cuadre diario de caja y bancos."""
from alembic import op
import sqlalchemy as sa

revision = "a1c0ad2e2026"
down_revision = "f62026ac0456"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "cuadres_caja",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("cuenta_id", sa.Integer(), sa.ForeignKey("cuentas_dinero.id"), nullable=False),
        sa.Column("fecha", sa.Date(), nullable=False),
        sa.Column("saldo_sistema", sa.Numeric(12, 2), nullable=False),
        sa.Column("saldo_contado", sa.Numeric(12, 2), nullable=False),
        sa.Column("observacion", sa.Text(), nullable=True),
        sa.Column("registrado_por_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actualizado_en", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("cuenta_id", "fecha", name="uq_cuadres_caja_cuenta_fecha"),
    )
    op.create_index("ix_cuadres_caja_id", "cuadres_caja", ["id"])
    op.create_index("ix_cuadres_caja_fecha", "cuadres_caja", ["fecha"])


def downgrade():
    op.drop_table("cuadres_caja")
