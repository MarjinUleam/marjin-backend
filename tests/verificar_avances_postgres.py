r"""Verificación opcional en PostgreSQL temporal, sin usar la base configurada.

Desde la raíz del repositorio: venv\Scripts\python.exe tests/verificar_avances_postgres.py
Requiere binarios locales de PostgreSQL (PG_BIN o instalación 18 en Windows).
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("PG_BIN", r"C:\Program Files\PostgreSQL\18\bin"))


def run(args, **kwargs):
    # PostgreSQL hereda los handles del lanzador en Windows: no usar PIPE
    # al arrancar el servicio, o communicate() espera a que éste termine.
    if Path(args[0]).name == "pg_ctl.exe":
        with tempfile.TemporaryFile(mode="w+", encoding="utf-8") as output:
            result = subprocess.run(args, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=30, **kwargs)
            output.seek(0)
            message = output.read()
        if result.returncode:
            raise RuntimeError(message)
        return message
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **kwargs)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    return result.stdout


def verify(url):
    # Estas variables se establecen antes de importar la configuración.
    os.environ.update(DATABASE_URL=url, SECRET_KEY="prueba-postgres-temporal")
    sys.path.insert(0, str(ROOT))
    from fastapi import HTTPException
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from app.models.rol import Rol
    from app.models.usuario import Usuario
    from app.models.cliente import Cliente
    from app.models.tarea import Tarea
    from app.models.avance import HistorialAvance
    from app.schemas.avance import PasoActualizar
    from app.services import avance_service as service

    engine = create_engine(url)
    Session = sessionmaker(bind=engine, autoflush=False)
    env = {**os.environ, "DATABASE_URL": url}
    run([sys.executable, "-m", "alembic", "upgrade", "d6a1f3e8c742"], env=env)
    with Session() as db:
        rol = db.query(Rol).filter_by(codigo="trabajador").first()
        if rol is None:
            rol = Rol(codigo="trabajador", nombre="Trabajador")
            db.add(rol)
            db.flush()
        user = Usuario(rol_id=rol.id, nombre="Persona de prueba", cedula="0000000001", email="prueba@example.test", password_hash="test")
        db.add(user)
        db.flush()
        client = Cliente(nombre_cliente="Cliente temporal", ruc_cedula="1790000000001", usuario_responsable_id=user.id, creado_por_id=user.id)
        db.add(client)
        db.flush()
        task = Tarea(titulo="Nota conservada", tipo="declaracion", cliente_id=client.id, usuario_asignado_id=user.id, asignado_por_id=user.id, paso_facturas_descargadas="Hasta agosto")
        db.add(task)
        db.commit()
        uid, cid, tid = user.id, client.id, task.id
    run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env)
    barrier = Barrier(2)

    def concurrent_edit(step):
        with Session() as db:
            user = db.get(Usuario, uid)
            barrier.wait(timeout=10)
            try:
                service.actualizar(db, user, cid, 2026, 8, PasoActualizar(paso=step, estado="completado", version=0))
                return 200
            except HTTPException as error:
                db.rollback()
                return error.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(concurrent_edit, ["facturas", "compras"])) == [200, 409]
    with Session() as db:
        user = db.get(Usuario, uid)
        current = service.obtener(db, user, cid, 2026, 8)
        assert current.version == 1 and current.completados == 1
        assert db.query(HistorialAvance).count() == 1
        assert db.get(Tarea, tid).paso_facturas_descargadas == "Hasta agosto"
        service.actualizar(db, user, cid, 2026, 8, PasoActualizar(paso="ventas", estado="sin_documentos", version=1))
        assert service.obtener(db, user, cid, 2026, 8).version == 2
    # Las pantallas nuevas envían el paso que estaban editando: dos pasos
    # distintos se combinan, mientras un mismo paso conserva el conflicto.
    from app.schemas.avance import PasoRespuesta
    def merge_edit(step):
        with Session() as db:
            user = db.get(Usuario, uid)
            barrier.wait(timeout=10)
            service.actualizar(db, user, cid, 2026, 9,
                PasoActualizar(paso=step, estado="completado", version=0,
                    anterior=PasoRespuesta(estado="pendiente")))
            return 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(merge_edit, ["facturas", "compras"])) == [200, 200]
    with Session() as db:
        user = db.get(Usuario, uid)
        current = service.obtener(db, user, cid, 2026, 9)
        assert current.version == 2 and current.completados == 2
        for step in ["ventas", "retenciones"]:
            current = service.actualizar(db, user, cid, 2026, 9,
                PasoActualizar(paso=step, estado="completado", version=current.version))
    def concurrent_month_review(_):
        with Session() as db:
            user = db.get(Usuario, uid)
            current = service.obtener(db, user, cid, 2026, 9)
            barrier.wait(timeout=10)
            return service.revisar_mes(db, user, cid, 2026, 9, current.version).revision_estado
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(concurrent_month_review, [1, 2])) == ["en_revision", "en_revision"]
    with Session() as db:
        assert db.query(HistorialAvance).filter_by(accion="revision_mes").count() == 1
        user = db.get(Usuario, uid)
        assert service.obtener(db, user, cid, 2026, 9).revision_estado == "en_revision"
        assert db.query(Tarea).filter(Tarea.calendario_vencimiento_id.isnot(None)).count() == 0
    def concurrent_review(_):
        with Session() as db:
            user = db.get(Usuario, uid)
            barrier.wait(timeout=10)
            return service.enviar_revision(db, user, cid, 2026, 9).declaraciones[0].id
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(concurrent_review, [1, 2]))
        assert ids[0] == ids[1]
    with Session() as db:
        assert db.query(Tarea).filter(Tarea.calendario_vencimiento_id.isnot(None)).count() == 1
    run([sys.executable, "-m", "alembic", "downgrade", "d6a1f3e8c742"], env=env)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT paso_facturas_descargadas FROM tareas WHERE id=:id"), {"id": tid}).scalar_one() == "Hasta agosto"
        assert conn.execute(text("SELECT to_regclass('avances_mensuales')")).scalar_one() is None
    run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env)
    engine.dispose()
    print("PostgreSQL: migraciones completas, downgrade, notas antiguas combinación de pasos, revisión mensual persistente y envíos concurrentes sin duplicados correctos.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="marjin-pg-test-") as directory:
        data = str(Path(directory) / "data")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        run([str(BIN / "initdb.exe"), "-D", data, "-U", "marjin_test", "-A", "trust", "--no-locale", "--encoding=UTF8"])
        started = False
        try:
            run([str(BIN / "pg_ctl.exe"), "-D", data, "-l", str(Path(directory) / "postgres.log"), "-o", f"-h 127.0.0.1 -p {port} -F", "-w", "start"])
            started = True
            verify(f"postgresql+psycopg2://marjin_test@127.0.0.1:{port}/postgres")
        finally:
            if started:
                run([str(BIN / "pg_ctl.exe"), "-D", data, "-m", "fast", "-w", "stop"])
