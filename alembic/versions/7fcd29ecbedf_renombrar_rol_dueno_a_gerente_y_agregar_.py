"""renombrar rol dueno a gerente y agregar rol administrador

Migración de DATOS (no de esquema): el rol "dueño" pasa a llamarse
"gerente" (sin cambiar su id, así que todos los usuarios que ya lo tenían
quedan con el rol renombrado automáticamente), y se agrega el nuevo rol
"administrador", que ahora es quien administra usuarios, contraseñas y
dispositivos — responsabilidades que antes tenía "dueño"/"gerente".

Revision ID: 7fcd29ecbedf
Revises: d509c7f825d7
Create Date: 2026-08-10 11:14:14.801039

"""
from alembic import op
import sqlalchemy as sa


revision = '7fcd29ecbedf'
down_revision = 'd509c7f825d7'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text("UPDATE roles SET nombre = 'gerente' WHERE nombre = 'dueño'"))
    op.execute(sa.text(
        "INSERT INTO roles (nombre) "
        "SELECT 'administrador' WHERE NOT EXISTS (SELECT 1 FROM roles WHERE nombre = 'administrador')"
    ))


def downgrade() -> None:
    op.execute(sa.text("UPDATE roles SET nombre = 'dueño' WHERE nombre = 'gerente'"))
    # Solo borra el rol "administrador" si ya nadie lo tiene asignado, para
    # no violar la FK usuarios.rol_id ni borrar en silencio cuentas reales.
    op.execute(sa.text(
        "DELETE FROM roles WHERE nombre = 'administrador' "
        "AND id NOT IN (SELECT DISTINCT rol_id FROM usuarios)"
    ))
