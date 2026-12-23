r"""Jornada real por HTTP y Electron, con PostgreSQL y archivos desechables.

Ejecutar desde Backend: .\venv\Scripts\python.exe tests\integracion_roles_postgres.py
Nunca escribe en DATABASE_URL: crea y elimina exclusivamente marjin_qa_roles_*.
Las credenciales y los tokens de la simulación no se guardan en el informe.
"""
from __future__ import annotations

import hashlib
import csv
import io
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
# Escritorio: carpeta Frontend/ (repositorio único), o el repositorio marjin-desktop
# clonado junto a este, o la ruta indicada en MARJIN_DESKTOP_DIR.
FRONTEND = Path(os.environ.get("MARJIN_DESKTOP_DIR") or (ROOT / "Frontend" if (ROOT / "Frontend").is_dir() else ROOT.parent / "marjin-desktop"))
sys.path.insert(0, str(BACKEND))

from sqlalchemy import create_engine, inspect, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import Base  # noqa: E402
from app.core.security import hash_password  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.rol import Rol  # noqa: E402
from app.models.usuario import Usuario  # noqa: E402


def huella(engine):
    """Comparación privada y determinista de todos los datos originales."""
    digest = hashlib.sha256()
    counts = {}
    with engine.connect() as conn:
        for table in sorted(inspect(engine).get_table_names()):
            quoted = engine.dialect.identifier_preparer.quote(table)
            rows = conn.execute(text(f"SELECT * FROM {quoted}")).mappings()
            values = sorted(json.dumps(dict(row), sort_keys=True, default=str) for row in rows)
            counts[table] = len(values)
            digest.update(table.encode())
            for value in values:
                digest.update(value.encode())
    return digest.hexdigest(), counts


def main():
    original_url = make_url(settings.DATABASE_URL)
    assert original_url.host in {"localhost", "127.0.0.1", "::1"}, "Solo base local"
    original = create_engine(original_url)
    antes, counts = huella(original)
    with Session(original) as db:
        people = db.query(Usuario).filter(Usuario.email.in_([
            "trabajadora1@example.com", "trabajadora2@example.com",
        ])).order_by(Usuario.email).all()
        assert len(people) == 2 and all(p.activo and p.rol.codigo == "trabajador" for p in people)
        workers = [(p.nombre, p.email, p.cedula) for p in people]

    artifacts = Path(tempfile.mkdtemp(prefix="marjin-jornada-real-"))
    dbname = "marjin_qa_roles_" + secrets.token_hex(6)
    assert dbname.startswith("marjin_qa_roles_") and dbname != original_url.database
    qa_url = original_url.set(database=dbname)
    qa_password = secrets.token_urlsafe(18)
    checks = []
    proc = None
    qa_engine = None
    created = False
    report = {"base_original_modificada": None, "casos": checks, "capturas": str(artifacts), "resultado": "en_proceso"}
    log = (artifacts / "backend.log").open("w", encoding="utf-8")
    def check(name, condition):
        checks.append({"caso": name, "ok": bool(condition)})
        if not condition:
            raise AssertionError(name)
    try:
        with original.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(f'CREATE DATABASE "{dbname}"'))
        created = True
        qa_engine = create_engine(qa_url)
        Base.metadata.create_all(qa_engine)
        with Session(qa_engine) as db:
            roles = {code: Rol(codigo=code, nombre=name) for code, name in [
                ("gerente", "Gerente"), ("administrador", "Administrador"), ("trabajador", "Trabajador"),
            ]}
            db.add_all(roles.values())
            db.flush()
            seeded = [
                ("Gerente QA", "gerente.qa@example.com", "0000000901", "gerente"),
                ("Administrador QA", "admin.qa@example.com", "0000000902", "administrador"),
                (*workers[0], "trabajador"), (*workers[1], "trabajador"),
            ]
            for name, email, cedula, role in seeded:
                db.add(Usuario(nombre=name, email=email, cedula=cedula, rol_id=roles[role].id,
                    password_hash=hash_password(qa_password), activo=True, numero_telefonico="0000000000",
                    debe_cambiar_password=(role == "trabajador")))
            db.commit()

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        env = {**os.environ, "DATABASE_URL": qa_url.render_as_string(hide_password=False),
            "SECRET_KEY": secrets.token_urlsafe(48), "PYTHONPATH": str(BACKEND), "ENVIRONMENT": "test"}
        proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
            "--port", str(port), "--no-access-log"], cwd=artifacts, env=env, stdout=log, stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for _ in range(100):
            try:
                with urlopen(base + "/", timeout=1):
                    break
            except OSError:
                if proc.poll() is not None:
                    raise RuntimeError("El backend aislado no pudo iniciarse")
                time.sleep(.1)
        else:
            raise RuntimeError("El backend aislado no respondió")

        tokens = {}
        profiles = {}
        def request(actor, method, path, data=None, expected=200, raw=None, content_type=None):
            headers = {}
            if actor in tokens:
                headers["Authorization"] = "Bearer " + tokens[actor]
            if raw is None and data is not None:
                raw = json.dumps(data).encode()
                content_type = "application/json"
            if content_type:
                headers["Content-Type"] = content_type
            try:
                response = urlopen(Request(base + path, data=raw, method=method, headers=headers), timeout=20)
            except HTTPError as error:
                response = error
            body = response.read()
            status = response.code
            check(f"{actor or 'sin sesión'}: {method} {path.split('?')[0]} -> {status} (esperado {expected})", status == expected)
            if not body:
                return None
            return json.loads(body) if "application/json" in response.headers.get("Content-Type", "") else body

        def login(actor, email, password):
            result = request(None, "POST", "/api/v1/auth/login", raw=urlencode({"username": email, "password": password}).encode(), content_type="application/x-www-form-urlencoded")
            tokens[actor] = result["access_token"]
            profiles[actor] = request(actor, "GET", "/api/v1/auth/me")

        def upload(actor, path, filename, content=b"%PDF-1.4\nQA sin datos reales\n", expected=201):
            boundary = "marjinqa" + secrets.token_hex(8)
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="archivo"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + content + f"\r\n--{boundary}--\r\n".encode()
            return request(actor, "POST", path, expected=expected, raw=body, content_type=f"multipart/form-data; boundary={boundary}")

        request(None, "GET", "/api/v1/tareas", expected=401)
        request(None, "POST", "/api/v1/auth/login", raw=urlencode({"username": workers[0][1], "password": "incorrecta"}).encode(), content_type="application/x-www-form-urlencoded", expected=401)
        for actor, email in [("gerente", "gerente.qa@example.com"), ("admin", "admin.qa@example.com"), ("uno", workers[0][1]), ("dos", workers[1][1])]:
            login(actor, email, qa_password)
        check("Ambas cuentas nuevas exigen cambiar contraseña", profiles["uno"]["debe_cambiar_password"] and profiles["dos"]["debe_cambiar_password"])
        for actor in ["uno", "dos"]:
            me = request(actor, "PUT", "/api/v1/auth/me", {"password": qa_password})
            check("Cambio de contraseña solo en la copia QA", not me["debe_cambiar_password"])
        request("uno", "GET", "/api/v1/usuarios", expected=403)
        request("admin", "GET", "/api/v1/avances?anio=2026&mes=10", expected=403)
        request("admin", "GET", "/api/v1/dinero/cuentas", expected=403)

        caja = request("gerente", "POST", "/api/v1/dinero/cuentas", {"nombre": "Caja QA", "tipo": "caja", "saldo_inicial": "200.00"}, 201)
        banco = request("gerente", "POST", "/api/v1/dinero/cuentas", {"nombre": "Banco QA", "tipo": "banco", "saldo_inicial": "1000.00"}, 201)
        request("uno", "POST", "/api/v1/dinero/cuentas", {"nombre": "No permitido", "tipo": "banco"}, 403)
        cuentas_worker = request("uno", "GET", "/api/v1/dinero/cuentas")
        check("Trabajadoras no ven saldos bancarios", all(c["saldo"] is None and c["saldo_inicial"] is None for c in cuentas_worker))

        today = date.today()
        client = request("gerente", "POST", "/api/v1/clientes", {"nombre_cliente": "Taller Costa QA", "ruc_cedula": "1391234567001", "usuario_responsable_id": profiles["uno"]["id"], "tipo_contribuyente": "persona_natural", "regimen_tributario": "general", "periodicidad_iva": "mensual", "dia_atencion": 10, "inicio_servicio": f"{today.year}-01-01", "tarifa_mensual": "50.00", "medio_declaracion": "Portal de prueba", "observacion": "Recoger facturas hasta el día 8"}, 201)
        cid = client["id"]
        check("Día de atención individual y noveno dígito", client["dia_atencion"] == 10 and client["noveno_digito"] == 6)
        notes = request("gerente", "GET", f"/api/v1/clientes/{cid}/notas")
        check("Observación inicial guardada", any("día 8" in n["contenido"] for n in notes))
        request("dos", "GET", f"/api/v1/clientes/{cid}", expected=403)
        options = request("dos", "GET", "/api/v1/tareas/opciones/clientes-declaraciones")
        check("Catálogo compartido solo datos mínimos", any(c["id"] == cid for c in options) and all(set(c) == {"id", "nombre_cliente", "ruc_cedula"} for c in options))
        request("gerente", "PUT", f"/api/v1/clientes/{cid}", {"dia_atencion": 28}, expected=400)
        request("gerente", "PATCH", f"/api/v1/clientes/{cid}/reasignar", {"nuevo_responsable_id": profiles["admin"]["id"]}, expected=400)
        check("Reasignación inválida conserva responsable", request("gerente", "GET", f"/api/v1/clientes/{cid}")["usuario_responsable_id"] == profiles["uno"]["id"])

        dates = request("dos", "GET", f"/api/v1/vencimientos?cliente_id={cid}&anio={today.year}")
        monthly = [v for v in dates if v["tipo_declaracion"] == "iva_mensual"]
        check("Calendario compartido completo", len(monthly) == 12)
        due = next(v for v in monthly if v["periodo_mes"] == today.month)
        check("Atención anticipada conserva vencimiento oficial", due["fecha_atencion"][:10] != due["fecha_vencimiento"][:10])
        tid = request("dos", "POST", f"/api/v1/vencimientos/{due['id']}/crear-tarea", {}, 201)["id"]
        repeated = request("uno", "POST", f"/api/v1/vencimientos/{due['id']}/crear-tarea", {}, expected=201)
        check("Iniciar dos veces no duplica declaración", repeated["id"] == tid)
        taskpath = f"/api/v1/tareas/{tid}"
        check("Crear o leer no atribuye aportes", not request("dos", "GET", taskpath)["aportantes"])
        request("dos", "POST", "/api/v1/tareas", {"titulo": "Cobro ajeno rechazado", "tipo": "declaracion", "cliente_id": cid, "monto": "99.00"}, expected=403)
        request("uno", "POST", "/api/v1/tareas", {"titulo": "Monto negativo rechazado", "tipo": "otro", "cliente_id": cid, "monto": "-5"}, expected=422)
        request("uno", "POST", "/api/v1/tareas", {"titulo": "Calendario privado rechazado", "tipo": "otro", "cliente_id": cid, "calendario_vencimiento_id": due["id"]}, expected=400)
        check("Rechazos de alta no dejan pagos parciales", request("gerente", "GET", "/api/v1/pagos") == [])

        ap = f"/api/v1/avances/{cid}/{today.year}/{today.month}"
        v1 = request("uno", "GET", ap)
        v2 = request("dos", "GET", ap)
        request("uno", "PATCH", ap, {"paso": "facturas", "estado": "bloqueado", "observacion": "", "version": v1["version"]}, expected=422)
        current = request("uno", "PATCH", ap, {"paso": "facturas", "estado": "en_proceso", "observacion": "Faltan dos facturas del proveedor", "version": v1["version"]})
        request("dos", "PATCH", ap, {"paso": "facturas", "estado": "completado", "observacion": "No debe sobrescribir", "version": v2["version"]}, expected=409)
        for index, step in enumerate(["facturas", "compras", "ventas", "retenciones", "conciliacion", "contabilidad"]):
            actor = "uno" if index % 2 == 0 else "dos"
            current = request(actor, "PATCH", ap, {"paso": step, "estado": "completado", "observacion": f"{step}: revisado por {actor}", "version": current["version"]})
        check("Segunda trabajadora continúa sin reasignar", {p["id"] for p in current["aportantes"]} == {profiles["uno"]["id"], profiles["dos"]["id"]})
        def simultaneous(actor):
            payload = {"paso": "facturas", "estado": "completado", "observacion": f"Edición simultánea de {actor}", "version": current["version"]}
            req = Request(base + ap, method="PATCH", data=json.dumps(payload).encode(), headers={"Authorization": "Bearer " + tokens[actor], "Content-Type": "application/json"})
            try:
                with urlopen(req, timeout=20) as response:
                    return response.code
            except HTTPError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            simultaneous_statuses = sorted(pool.map(simultaneous, ["uno", "dos"]))
        check("Dos guardados simultáneos no sobrescriben silenciosamente", simultaneous_statuses == [200, 409])
        history = request("gerente", "GET", ap + "/historial")
        check("Historial registra ambas autoras", {profiles["uno"]["id"], profiles["dos"]["id"]}.issubset({h["usuario_id"] for h in history}))
        request("dos", "POST", taskpath + "/comentarios", {"comentario": "Continué la conciliación y adjunté el respaldo"}, 201)
        doc = upload("dos", taskpath + "/documentos", "respaldo-qa.pdf")
        upload("uno", taskpath + "/documentos", "ejecutable.exe", b"no permitido", expected=400)
        upload("uno", taskpath + "/documentos", "enorme.pdf", b"x" * (15 * 1024 * 1024 + 1), expected=400)
        docs = request("uno", "GET", taskpath + "/documentos")
        check("Documento compartido visible", len(docs) == 1 and docs[0]["id"] == doc["id"])
        download = docs[0].get("url_descarga") or docs[0].get("archivo_url")
        check("Documento devuelve URL firmada no vacía", bool(download) and "token=" in download)
        if download.startswith(base):
            download = download[len(base):]
        check("Descarga firmada disponible", b"QA sin datos reales" in request(None, "GET", download))
        bare = download.split("?")[0]
        request(None, "GET", bare + "?token=invalido", expected=403)

        request("dos", "PATCH", taskpath + "/requisitos-listos", {})
        request("uno", "PATCH", taskpath + "/declarar", {}, expected=403)
        request("dos", "PATCH", taskpath + "/estado", {"estado": "completada"}, expected=403)
        request("gerente", "PATCH", taskpath + "/declarar", {"medio_declaracion": "Portal MARJIN QA", "observacion": "Presentación simulada en base desechable"})
        closed = request("dos", "GET", taskpath)
        check("Solo gerencia presenta y conserva medio escrito", closed["declarado"] and closed["medio_declaracion"] == "Portal MARJIN QA")
        request("dos", "PATCH", taskpath + "/estado", {"estado": "en_proceso"}, expected=403)
        locked = request("uno", "GET", ap)
        check("Avance presentado queda bloqueado", not locked["editable"])
        request("gerente", "PATCH", taskpath + "/estado", {"estado": "en_proceso"})
        check("Gerente puede reabrir", request("dos", "GET", ap)["editable"])

        personal = request("uno", "POST", "/api/v1/tareas", {"titulo": "Archivo individual QA", "tipo": "otro", "cliente_id": cid}, 201)
        request("dos", "GET", f"/api/v1/tareas/{personal['id']}", expected=403)
        payment = request("uno", "POST", f"/api/v1/pagos/por-tarea/{personal['id']}", {"monto": "30.00"}, 201)
        request("dos", "GET", f"/api/v1/pagos/por-tarea/{personal['id']}", expected=403)
        stored_before = len(list((artifacts / "uploads").rglob("*.*")))
        upload("dos", f"/api/v1/pagos/{payment['id']}/comprobantes", "ajeno.pdf", expected=403)
        check("Rechazo de comprobante no deja archivo huérfano", len(list((artifacts / "uploads").rglob("*.*"))) == stored_before)

        movement = request("uno", "POST", "/api/v1/dinero/movimientos", {"cuenta_id": caja["id"], "tipo": "ingreso", "concepto": "cobro", "monto": "30.00", "cliente_id": cid}, 201)
        check("Responsable del dinero automático", movement["responsable_id"] == profiles["uno"]["id"])
        request("dos", "POST", "/api/v1/dinero/movimientos", {"cuenta_id": caja["id"], "tipo": "ingreso", "concepto": "cobro", "monto": "10.00", "responsable_id": profiles["uno"]["id"]}, expected=403)
        request("uno", "POST", "/api/v1/dinero/movimientos", {"cuenta_id": caja["id"], "tipo": "ingreso", "concepto": "cobro", "monto": "0.00"}, expected=422)
        transfer = request("gerente", "POST", "/api/v1/dinero/transferencias", {"cuenta_origen_id": caja["id"], "cuenta_destino_id": banco["id"], "operacion": "deposito_caja", "monto": "50.00"}, 201)
        check("Caja al banco genera partida enlazada", len(transfer) == 2 and len({m["grupo_transferencia"] for m in transfer}) == 1)
        balances = {c["id"]: Decimal(c["saldo"]) for c in request("gerente", "GET", "/api/v1/dinero/cuentas")}
        check("Saldos exactos después de traslado", balances[caja["id"]] == Decimal("180.00") and balances[banco["id"]] == Decimal("1050.00"))
        request("uno", "PATCH", f"/api/v1/dinero/movimientos/{transfer[0]['id']}/anular", {"motivo": "No permitido"}, expected=403)
        request("gerente", "PATCH", f"/api/v1/dinero/movimientos/{transfer[0]['id']}/anular", {"motivo": "Reversión de ensayo"})
        balances = {c["id"]: Decimal(c["saldo"]) for c in request("gerente", "GET", "/api/v1/dinero/cuentas")}
        check("Anular revierte ambos lados", balances[caja["id"]] == Decimal("230.00") and balances[banco["id"]] == Decimal("1000.00"))

        request("gerente", "PUT", f"/api/v1/clientes/{cid}/mensualidades/{today.year}/{today.month}", {"monto": "50.00"})
        receipt = {"solicitud_id": str(uuid4()), "cuenta_id": caja["id"], "monto": "20.00", "importe_mes": "50.00", "fecha": today.isoformat()}
        path = f"/api/v1/clientes/{cid}/mensualidades/{today.year}/{today.month}/recibos"
        first = request("gerente", "POST", path, receipt, 201)
        second = request("gerente", "POST", path, receipt, 201)
        check("Doble clic en cobro no duplica dinero", first == second)
        request("gerente", "POST", path, {**receipt, "solicitud_id": str(uuid4()), "monto": "40.00"}, expected=400)
        request("dos", "POST", path, {**receipt, "solicitud_id": str(uuid4())}, expected=403)

        resources = upload("gerente", "/api/v1/recursos-compartidos?nombre=Plantilla%20QA", "plantilla.pdf")
        request("gerente", "POST", f"/api/v1/recursos-compartidos/{resources['id']}/permisos", {"usuario_id": profiles["dos"]["id"], "tipo_permiso": "lectura"}, 201)
        visible = request("dos", "GET", "/api/v1/recursos-compartidos")
        hidden = request("uno", "GET", "/api/v1/recursos-compartidos")
        check("Recurso compartido solo con la cuenta elegida", any(r["id"] == resources["id"] for r in visible) and all(r["id"] != resources["id"] for r in hidden))
        signed_resource = next(r for r in visible if r["id"] == resources["id"])["archivo_url"]
        check("Recurso autorizado se descarga", b"QA sin datos reales" in request(None, "GET", signed_resource))
        request("uno", "POST", f"/api/v1/recursos-compartidos/{resources['id']}/permisos", {"usuario_id": profiles["uno"]["id"], "tipo_permiso": "lectura"}, expected=403)
        for role in ["uno", "dos", "gerente"]:
            for export in ["clientes", "tareas", "pagos"]:
                data = request(role, "GET", f"/api/v1/exportar/{export}")
                check(f"Exportación CSV de {role}/{export} es un archivo", isinstance(data, bytes))
                reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
                header = {"clientes": "Cliente", "tareas": "Tarea", "pagos": "ID"}[export]
                check(f"Exportación CSV de {role}/{export} tiene cabeceras válidas", header in reader.fieldnames)
                rows = list(reader)
                visible_data = request(role, "GET", f"/api/v1/{export}")
                key = {"clientes": "nombre_cliente", "tareas": "titulo", "pagos": "id"}[export]
                check(f"CSV de {role}/{export} conserva exactamente la visibilidad del rol", {r[header] for r in rows} == {str(r[key]) for r in visible_data})
                if role == "dos" and export in {"clientes", "pagos"}:
                    check(f"Segunda trabajadora no exporta {export} privados", rows == [])
        notices = request("gerente", "GET", "/api/v1/notificaciones")
        check("Entrega de preparación notifica a gerencia", any(n["tipo"] == "requisitos_listos" for n in notices))
        notice = notices[0]
        request("dos", "PATCH", f"/api/v1/notificaciones/{notice['id']}/leer", expected=404)
        request("gerente", "PATCH", f"/api/v1/notificaciones/{notice['id']}/leer")

        sem = request("gerente", "POST", "/api/v1/clientes", {"nombre_cliente": "Artesanías del Malecón QA", "ruc_cedula": "1391234575001", "usuario_responsable_id": profiles["uno"]["id"], "tipo_contribuyente": "persona_natural", "regimen_tributario": "rimpe_emprendedor", "periodicidad_iva": "semestral"}, 201)
        semid = sem["id"]
        for month in range(1, 7):
            path = f"/api/v1/avances/{semid}/{today.year}/{month}"
            state = request("uno", "GET", path)
            for step in ["facturas", "compras", "ventas", "retenciones", "conciliacion", "contabilidad"]:
                if month == 3 and step == "ventas":
                    continue
                state = request("uno" if month % 2 else "dos", "PATCH", path, {"paso": step, "estado": "completado", "observacion": "Preparación semestral QA", "version": state["version"]})
        sempath = f"/api/v1/avances/{semid}/{today.year}/6"
        request("dos", "POST", sempath + "/revision", expected=400)
        marchpath = f"/api/v1/avances/{semid}/{today.year}/3"
        march = request("dos", "GET", marchpath)
        request("dos", "PATCH", marchpath, {"paso": "ventas", "estado": "completado", "observacion": "Se recuperaron las ventas de marzo", "version": march["version"]})
        semester = request("dos", "POST", sempath + "/revision")
        check("Semestre incompleto se rechaza; seis meses completos permiten revisión", any(d["estado"] == "requisitos_listos" for d in semester["declaraciones"]))
        report["verificaciones_http"] = len(checks)
        print(f"HTTP con PostgreSQL real: {len(checks)} verificaciones correctas; iniciando interfaz Electron.", flush=True)

        context = {"base": base, "artifacts": str(artifacts), "clienteId": cid, "tareaId": tid,
            "personalId": personal["id"], "anio": today.year, "mes": today.month,
            "emails": {"uno": workers[0][1], "dos": workers[1][1], "gerente": "gerente.qa@example.com"}}
        ui_env = {**os.environ, "MARJIN_QA_CONTEXT": json.dumps(context), "MARJIN_QA_PASSWORD": qa_password}
        ui_env.pop("ELECTRON_RUN_AS_NODE", None)
        ui = subprocess.run([str(FRONTEND / "node_modules/electron/dist/electron.exe"),
            str(FRONTEND / "tests/jornada_real.electron.cjs")], cwd=FRONTEND, env=ui_env,
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(ui.stdout, flush=True)
        if ui.returncode:
            print(ui.stderr[-6000:], flush=True)
        check("Jornada completa en interfaz y PostgreSQL", ui.returncode == 0)
        report["interfaz"] = json.loads((artifacts / "interfaz-informe.json").read_text(encoding="utf-8"))
        report["resultado"] = "correcto"
    except Exception as exc:
        report["resultado"] = "fallo"
        report["error"] = f"{type(exc).__name__}: {exc}"
        print(report["error"], flush=True)
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        log.close()
        if qa_engine is not None:
            qa_engine.dispose()
        if created:
            with original.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
                conn.execute(text("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname=:db AND pid<>pg_backend_pid()"), {"db": dbname})
                conn.execute(text(f'DROP DATABASE "{dbname}"'))
            report["base_temporal_eliminada"] = True
        despues, final_counts = huella(original)
        report["base_original_modificada"] = antes != despues
        report["conteos_originales_conservados"] = counts == final_counts
        original.dispose()
        destination = FRONTEND / "dist/verificacion-jornada-roles.json"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Informe: {destination}", flush=True)
        print(f"Base original conservada: {antes == despues}. Base QA eliminada: {report.get('base_temporal_eliminada', False)}.", flush=True)
    return 0 if report["resultado"] == "correcto" and not report["base_original_modificada"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
