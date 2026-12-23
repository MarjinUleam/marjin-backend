"""Revisión de cada mes independiente de la declaración tributaria."""
from alembic import op
import sqlalchemy as sa

revision = "c32026d9e123"
down_revision = "b22026c8d012"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("avances_mensuales", sa.Column("revision_enviada_en", sa.DateTime(timezone=True)))
    op.add_column("avances_mensuales", sa.Column("revision_enviada_por_id", sa.Integer()))
    op.add_column("avances_mensuales", sa.Column("revision_revisada_en", sa.DateTime(timezone=True)))
    op.add_column("avances_mensuales", sa.Column("revision_revisada_por_id", sa.Integer()))
    op.create_foreign_key("fk_avance_revision_envio", "avances_mensuales", "usuarios", ["revision_enviada_por_id"], ["id"])
    op.create_foreign_key("fk_avance_revision_revisor", "avances_mensuales", "usuarios", ["revision_revisada_por_id"], ["id"])


def downgrade():
    op.drop_constraint("fk_avance_revision_revisor", "avances_mensuales", type_="foreignkey")
    op.drop_constraint("fk_avance_revision_envio", "avances_mensuales", type_="foreignkey")
    for columna in ("revision_revisada_por_id", "revision_revisada_en", "revision_enviada_por_id", "revision_enviada_en"):
        op.drop_column("avances_mensuales", columna)
