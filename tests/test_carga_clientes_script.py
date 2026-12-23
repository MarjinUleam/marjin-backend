"""Carga de clientes: SQLite aislada y datos ficticios; nunca la base real."""
import json
import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import create_engine
from sqlalchemy import event
from sqlalchemy.orm import sessionmaker
import pytest

from app.models.auditoria import Auditoria
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.cliente import Cliente
from app.models.gestion_cliente import NotaCliente
from scripts.cargar_clientes import importar_clientes, preparar_filas
from scripts.cargar_clientes import leer_payload


def fila(numero=7, documento="0911111111001", **campos):
    datos = {
        "nombre_cliente": "Cliente ficticio de carga",
        "ruc_cedula": documento,
        "tipo_contribuyente": None,
        "regimen_tributario": "por_confirmar",
        "observacion": "Nota ficticia que debe conservarse.",
    }
    datos.update(campos)
    return {"fila": numero, "datos": datos, "incidencias": []}


def payload(*filas):
    return {"origen": {"archivo": "ficticio.xlsx", "hoja": "Clientes", "sha256": "0" * 64}, "clientes": list(filas)}


def test_carga_lote_del_backend_sin_archivo_explicito(tmp_path):
    carpeta = tmp_path / 'datos'
    carpeta.mkdir()
    esperado = payload(fila())
    (carpeta / 'clientes_preparados.json').write_text(json.dumps(esperado), encoding='utf-8')
    assert leer_payload(backend=tmp_path) == esperado


def test_archivo_explicito_tiene_prioridad_sobre_lote_instalado(tmp_path):
    carpeta = tmp_path / 'datos'
    carpeta.mkdir()
    (carpeta / 'clientes_preparados.json').write_text(json.dumps(payload(fila())), encoding='utf-8')
    alternativo = tmp_path / 'otra-carga.json'
    esperado = payload(fila(documento='0922222222001'))
    alternativo.write_text(json.dumps(esperado), encoding='utf-8')
    assert leer_payload(alternativo, tmp_path) == esperado


def fabrica(db):
    db.rollback()
    return sessionmaker(bind=db.get_bind(), autoflush=False)


def conteos(db):
    return tuple(db.query(modelo).count() for modelo in (
        Cliente, NotaCliente, Auditoria, CalendarioVencimientoSRI,
    ))


def test_preserva_ceros_y_no_inventa_clasificacion_ni_condiciones():
    plan = preparar_filas(payload(fila(regimen_tributario=None)))
    assert not plan["pendientes"]
    datos = plan["validas"][0]["datos"]
    assert datos["ruc_cedula"] == "0911111111001"
    assert datos["regimen_tributario"] == "por_confirmar"
    for campo in ("tipo_contribuyente", "inicio_servicio", "dia_atencion", "tarifa_mensual", "periodicidad_iva"):
        assert datos.get(campo) is None


@pytest.mark.parametrize("documento", ["", "123456789", "123456789012", "０９１１１１１１１１００１", 911111111001])
def test_documentos_ambiguos_no_se_rellenan_ni_convierten(documento):
    plan = preparar_filas(payload(fila(documento=documento)))
    assert not plan["validas"]
    assert len(plan["pendientes"]) == 1


def test_respeta_incidencias_de_identidad_y_rechaza_longitudes_excesivas():
    conflicto = fila()
    conflicto["incidencias"] = ["Conflicto de identidad pendiente de revisar."]
    plan = preparar_filas(payload(conflicto, fila(8, "0922222222001", nombre_cliente="x" * 151)))
    assert not plan["validas"]
    assert {p["fila"] for p in plan["pendientes"]} == {7, 8}


def test_duplicados_con_datos_distintos_no_eligen_identidad_arbitraria():
    plan = preparar_filas(payload(fila(), fila(8, nombre_cliente="Otro nombre ficticio")))
    assert not plan["validas"]
    assert {p["fila"] for p in plan["pendientes"]} == {7, 8}


def test_simulacion_solo_lectura_sin_insertar_ni_auditar(db, mundo):
    antes = conteos(db)
    factory = fabrica(db)
    escrituras = []

    def observar(_conn, _cursor, sentencia, _parametros, _contexto, _executemany):
        if sentencia.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER")):
            escrituras.append(sentencia.split()[0])

    event.listen(db.get_bind(), "before_cursor_execute", observar)
    try:
        resultado = importar_clientes(preparar_filas(payload(fila())), session_factory=factory)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", observar)
    assert resultado["nuevos"] == 1
    assert resultado["creados"] == 0
    assert resultado["aplicado"] is False
    assert escrituras == []
    assert conteos(db) == antes


def test_aplicar_conserva_nota_autor_y_regimen_pendiente_es_idempotente(db, mundo):
    gerente_id = mundo.gerente.id
    factory = fabrica(db)
    plan = preparar_filas(payload(fila()))
    resultado = importar_clientes(plan, aplicar=True, session_factory=factory, anio=2026)
    assert resultado["creados"] == 1
    assert resultado["vencimientos"] == 0
    cliente = db.query(Cliente).filter_by(ruc_cedula="0911111111001").one()
    assert cliente.usuario_responsable_id == cliente.creado_por_id == gerente_id
    assert cliente.regimen_tributario == "por_confirmar"
    nota = db.query(NotaCliente).filter_by(cliente_id=cliente.id).one()
    assert nota.autor_id == gerente_id
    assert nota.contenido == "Nota ficticia que debe conservarse."
    assert db.query(Auditoria).filter_by(tabla_afectada="clientes", registro_id=cliente.id).count() == 1
    antes = conteos(db)
    segundo = importar_clientes(plan, aplicar=True, session_factory=fabrica(db), anio=2026)
    assert segundo["creados"] == 0
    assert segundo["omitidos"] == 1
    assert conteos(db) == antes


def test_cliente_inactivo_existente_no_se_reactiva_ni_modifica(db, mundo):
    existente = mundo.cliente_ana
    existente.activo = False
    db.commit()
    cliente_id = existente.id
    responsable_id = existente.usuario_responsable_id
    nombre = existente.nombre_cliente
    documento = existente.ruc_cedula
    plan = preparar_filas(payload(fila(documento=documento, nombre_cliente="No sobrescribir")))
    resultado = importar_clientes(plan, aplicar=True, session_factory=fabrica(db))
    db.expire_all()
    actualizado = db.get(Cliente, cliente_id)
    assert resultado["omitidos"] == 1
    assert resultado["creados"] == 0
    assert actualizado.activo is False
    assert actualizado.nombre_cliente == nombre
    assert actualizado.usuario_responsable_id == responsable_id


def test_asigna_trabajadora_conservando_autoria_de_gerente(db, mundo):
    gerente_id = mundo.gerente.id
    responsable_id = mundo.ana.id
    correo = mundo.ana.email
    resultado = importar_clientes(preparar_filas(payload(fila())), aplicar=True,
        responsable_email=correo, session_factory=fabrica(db))
    assert resultado["creados"] == 1
    cliente = db.query(Cliente).filter_by(ruc_cedula="0911111111001").one()
    assert cliente.usuario_responsable_id == responsable_id
    assert cliente.creado_por_id == gerente_id


def test_rechaza_administrador_como_responsable_antes_de_escribir(db, mundo):
    correo = mundo.admin.email
    antes = conteos(db)
    with pytest.raises((ValueError, RuntimeError)):
        importar_clientes(preparar_filas(payload(fila())), aplicar=True,
            responsable_email=correo, session_factory=fabrica(db))
    assert conteos(db) == antes


def test_fallo_de_calendario_revierte_cliente_notas_auditoria_y_vencimientos(db, mundo, monkeypatch):
    from app.services import calendario_service
    original = calendario_service.generar_vencimientos_de_cliente
    llamadas = 0

    def falla_en_segundo_cliente(*args, **kwargs):
        nonlocal llamadas
        llamadas += 1
        if llamadas == 3:
            raise RuntimeError("Fallo ficticio al generar calendario")
        return original(*args, **kwargs)

    monkeypatch.setattr(calendario_service, "generar_vencimientos_de_cliente", falla_en_segundo_cliente)
    plan = preparar_filas(payload(fila(regimen_tributario="general"),
        fila(8, "0922222222001", regimen_tributario="general")))
    antes = conteos(db)
    with pytest.raises((ValueError, RuntimeError)):
        importar_clientes(plan, aplicar=True, session_factory=fabrica(db), anio=2026)
    assert llamadas == 3
    assert conteos(db) == antes


def test_regimen_conocido_reutiliza_calendario_sin_crear_tareas(db, mundo):
    from app.models.tarea import Tarea
    tareas_antes = db.query(Tarea).count()
    resultado = importar_clientes(preparar_filas(payload(fila(regimen_tributario="general"))),
        aplicar=True, session_factory=fabrica(db), anio=2026)
    assert resultado["creados"] == 1
    assert resultado["vencimientos"] == 24
    assert db.query(CalendarioVencimientoSRI).count() == 24
    assert db.query(Tarea).count() == tareas_antes


def test_cli_respeta_config_explicita_desde_carpeta_con_env_ajeno(tmp_path):
    from app.core.database import Base
    from app.models.rol import Rol
    from app.models.usuario import Usuario

    backend = Path(__file__).resolve().parents[1]
    url = "sqlite:///" + (tmp_path / "prueba.sqlite").as_posix()
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory.begin() as db:
        rol = Rol(nombre="Gerente", codigo="gerente")
        db.add(rol)
        db.flush()
        db.add(Usuario(rol_id=rol.id, nombre="Gerente ficticia", cedula="0000000001",
            email="gerente@prueba.example", password_hash="solo-prueba", activo=True))
    config = tmp_path / "elegido.env"
    config.write_text(f"DATABASE_URL={url}\nSECRET_KEY=solo-prueba\n", encoding="utf-8")
    antiguo = tmp_path / "carpeta-antigua"
    antiguo.mkdir()
    (antiguo / ".env").write_text("CAMPO_OBSOLETO=marcador-no-mostrar\n", encoding="utf-8")
    datos = tmp_path / "clientes.json"
    datos.write_text(json.dumps(payload(fila())), encoding="utf-8")
    try:
        resultado = subprocess.run([
            sys.executable, str(backend / "scripts/cargar_clientes.py"),
            "--archivo", str(datos), "--backend", str(backend),
            "--config", str(config), "--simular",
        ], cwd=antiguo, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1",
            "DATABASE_URL": "sqlite:///heredada-no-usar.sqlite"},
            capture_output=True, text=True, timeout=30)
        assert resultado.returncode == 0, resultado.stderr
        assert "Nuevos: 1" in resultado.stdout
        assert "Creados: 0" in resultado.stdout
        assert "marcador-no-mostrar" not in resultado.stdout + resultado.stderr
        assert not (antiguo / "heredada-no-usar.sqlite").exists()
        with factory() as db:
            assert db.query(Cliente).count() == 0
    finally:
        engine.dispose()
