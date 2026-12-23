"""Retirar preferencia de envío de notificaciones.

Revision ID: b22026c8d012
Revises: a12026b7c901
"""
from alembic import op
import sqlalchemy as sa

revision = "b22026c8d012"
down_revision = "a12026b7c901"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("usuarios", "notificaciones_por_email")


def downgrade():
    op.add_column("usuarios", sa.Column("notificaciones_por_email", sa.Boolean(), nullable=False, server_default=sa.false()))
