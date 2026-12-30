"""
Script de arranque: crea los roles base y los usuarios iniciales de Gerente
y Administrador. Ejecutar UNA sola vez, después de correr las migraciones
de Alembic:

    python seed.py

Se crean dos cuentas porque, en este sistema, cada rol administra cosas
distintas: el Gerente lleva el negocio (clientes, tareas, pagos, archivos)
pero ya NO puede crear usuarios ni resetear contraseñas — eso es exclusivo
del Administrador. Sin una cuenta de Administrador desde el arranque, nadie
podría crear las cuentas de los trabajadores.
"""
import os
import secrets

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.rol import Rol
from app.models.usuario import Usuario


def main():
    db = SessionLocal()
    try:
        # Por rol individual (no "si la tabla está vacía, crear los 3"):
        # una migración histórica (7fcd29ecbedf, el rename dueño->gerente)
        # inserta "administrador" incondicionalmente si no existe, así que
        # en una base NUEVA la tabla roles ya no está vacía cuando este
        # script corre — solo le falta gerente y trabajador.
        roles_necesarios = ["gerente", "trabajador", "administrador"]
        existentes = {r.nombre for r in db.query(Rol).all()}
        faltantes = [nombre for nombre in roles_necesarios if nombre not in existentes]
        if faltantes:
            # codigo = nombre al crearlos: son el mismo valor al nacer, pero
            # nombre queda libre para renombrarse más adelante sin que nada
            # deje de funcionar (todo el código de permisos compara codigo).
            db.add_all([Rol(nombre=nombre, codigo=nombre) for nombre in faltantes])
            db.commit()
            print(f"Roles creados: {', '.join(faltantes)}")

        rol_gerente = db.query(Rol).filter(Rol.nombre == "gerente").first()
        rol_administrador = db.query(Rol).filter(Rol.nombre == "administrador").first()

        # Los correos reales se pasan por el entorno: no se escriben aquí porque el repositorio es público.
        _crear_usuario_inicial(db, rol_gerente, nombre="Gerente", cedula="0000000000",
                               email=_correo("MARJIN_CORREO_GERENTE", "gerente@example.com"))
        _crear_usuario_inicial(db, rol_administrador, nombre="Administrador", cedula="0000000001",
                               email=_correo("MARJIN_CORREO_ADMINISTRADOR", "administrador@example.com"))
    finally:
        db.close()


def _correo(variable: str, por_defecto: str) -> str:
    # En minúsculas, como los guarda la API.
    return (os.environ.get(variable, "").strip() or por_defecto).lower()


def _crear_usuario_inicial(db, rol: Rol, nombre: str, cedula: str, email: str) -> None:
    existe = db.query(Usuario).filter((Usuario.email == email) | (Usuario.cedula == cedula)).first()
    if existe:
        print(f"El usuario {existe.email} ya existe, no se crea de nuevo.")
        return

    # Contraseña inicial de prueba: 12345678. Es pública (está en el código), por eso
    # la cuenta queda obligada a cambiarla en el primer inicio de sesión. Para usar
    # otra, define MARJIN_PASSWORD_INICIAL; con MARJIN_PASSWORD_INICIAL=aleatoria
    # se genera una distinta para cada cuenta.
    password = os.environ.get("MARJIN_PASSWORD_INICIAL") or "12345678"
    if password == "aleatoria":
        password = secrets.token_urlsafe(9)
    usuario = Usuario(
        rol_id=rol.id,
        nombre=nombre,
        cedula=cedula,
        email=email,
        password_hash=hash_password(password),
        activo=True,
        debe_cambiar_password=True,
    )
    db.add(usuario)
    db.commit()
    print(f"Usuario {rol.nombre} creado:")
    print(f"  email: {email}")
    print(f"  password: {password}")
    print("  (cámbiala apenas inicies sesión la primera vez)")


if __name__ == "__main__":
    main()
