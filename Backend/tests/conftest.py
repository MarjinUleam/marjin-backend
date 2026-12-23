"""
Fixtures para pruebas que sí tocan base de datos: una SQLite EN MEMORIA nueva
por prueba (nunca la base real, ni siquiera si hay un DATABASE_URL en el
ambiente — se fuerza acá antes de importar la app).
"""
import os
from decimal import Decimal
from types import SimpleNamespace

# Antes de importar cualquier cosa de app.*: app.core.config lee esto al importarse.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SECRET_KEY"] = "clave-solo-para-pruebas"

import pytest  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import app.models  # noqa: E402,F401  (registra todas las tablas en Base.metadata)
from app.core.database import Base  # noqa: E402
from app.models.cliente import Cliente  # noqa: E402
from app.models.cuenta_dinero import CuentaDinero  # noqa: E402
from app.models.rol import Rol  # noqa: E402
from app.models.usuario import Usuario  # noqa: E402


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    # autoflush=False igual que SessionLocal de la app: si una prueba pasa
    # con esto, no depende de un flush implícito que la app no tiene.
    sesion = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield sesion
    finally:
        sesion.close()
        engine.dispose()


def _usuario(db, rol, nombre, numero):
    usuario = Usuario(
        rol_id=rol.id,
        nombre=nombre,
        cedula=f"{numero:010d}",
        email=f"{nombre.lower().replace(' ', '.')}@empresa.test",
        password_hash="no-se-usa-en-estas-pruebas",
        activo=True,
        debe_cambiar_password=False,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


@pytest.fixture()
def mundo(db):
    """Un gerente, un administrador, dos trabajadoras y un cliente de cada una."""
    roles = {}
    for codigo, nombre in (("gerente", "Gerente"), ("administrador", "Administrador"), ("trabajador", "Trabajador")):
        rol = Rol(codigo=codigo, nombre=nombre)
        db.add(rol)
        roles[codigo] = rol
    db.commit()

    gerente = _usuario(db, roles["gerente"], "Gerente Uno", 1)
    admin = _usuario(db, roles["administrador"], "Admin Uno", 2)
    ana = _usuario(db, roles["trabajador"], "Ana Trabajadora", 3)
    beto = _usuario(db, roles["trabajador"], "Beto Trabajador", 4)

    def cliente(nombre, ruc, responsable, **extra):
        c = Cliente(
            nombre_cliente=nombre,
            ruc_cedula=ruc,
            usuario_responsable_id=responsable.id,
            creado_por_id=gerente.id,
            **extra,
        )
        db.add(c)
        db.commit()
        db.refresh(c)
        return c

    return SimpleNamespace(
        gerente=gerente,
        admin=admin,
        ana=ana,
        beto=beto,
        cliente_ana=cliente("Cliente de Ana", "0912345678001", ana),
        cliente_beto=cliente("Cliente de Beto", "0987654321001", beto, medio_declaracion="omega"),
        cliente=cliente,
    )


@pytest.fixture()
def cuentas(db):
    """La Caja y dos bancos (uno con saldo inicial), como las que da de alta el Gerente."""
    caja = CuentaDinero(nombre="Caja", tipo="caja")
    pichincha = CuentaDinero(nombre="Banco Pichincha", tipo="banco", saldo_inicial=Decimal("100.00"))
    guayaquil = CuentaDinero(nombre="Banco Guayaquil", tipo="banco")
    db.add_all([caja, pichincha, guayaquil])
    db.commit()
    return SimpleNamespace(caja=caja, pichincha=pichincha, guayaquil=guayaquil)
