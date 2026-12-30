"""Las cuentas iniciales toman correos y contraseña del entorno y no se duplican."""
import seed
from app.core.security import verify_password
from app.models.usuario import Usuario


def test_cuentas_iniciales_desde_el_entorno(db, monkeypatch):
    monkeypatch.setattr(seed, "SessionLocal", lambda: db)
    monkeypatch.setenv("MARJIN_CORREO_GERENTE", "Jefa@Empresa.test")
    monkeypatch.setenv("MARJIN_CORREO_ADMINISTRADOR", "Admin@Empresa.test")
    monkeypatch.setenv("MARJIN_PASSWORD_INICIAL", "temporal")
    seed.main()
    cuentas = {u.email: u for u in db.query(Usuario)}
    assert {e: u.rol.codigo for e, u in cuentas.items()} == {
        "jefa@empresa.test": "gerente", "admin@empresa.test": "administrador"}
    assert all(verify_password("temporal", u.password_hash) and u.debe_cambiar_password for u in cuentas.values())

    # Repetirlo con otros correos, o sin ellos, no crea más cuentas.
    for nombre in ("MARJIN_CORREO_GERENTE", "MARJIN_CORREO_ADMINISTRADOR", "MARJIN_PASSWORD_INICIAL"):
        monkeypatch.setenv(nombre, "")
    seed.main()
    assert db.query(Usuario).count() == 2
