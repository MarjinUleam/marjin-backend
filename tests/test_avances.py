from datetime import date

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import event

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.avance import AvanceMensual, HistorialAvance
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.notificacion import Notificacion
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.schemas.avance import PasoActualizar, ColaboradoresActualizar
from app.services import avance_service as servicio


def guardar(db, usuario, cliente_id, paso="facturas", estado="completado", observacion="", anio=2026, mes=8, version=None):
    if version is None:
        version = servicio.obtener(db, usuario, cliente_id, anio, mes).version
    return servicio.actualizar(db, usuario, cliente_id, anio, mes,
        PasoActualizar(paso=paso, estado=estado, observacion=observacion, version=version))


def completar(db, mundo, mes=8):
    for paso in servicio.PRINCIPALES:
        guardar(db, mundo.ana, mundo.cliente_ana.id, paso, mes=mes)


def declaracion(db, mundo, mes=8, tipo="iva_mensual"):
    vencimiento = CalendarioVencimientoSRI(cliente_id=mundo.cliente_ana.id,
        tipo_declaracion=tipo, periodo_anio=2026, periodo_mes=mes,
        noveno_digito=7, fecha_vencimiento=date(2026, min(mes + 1, 12), 20))
    db.add(vencimiento)
    db.flush()
    tarea = Tarea(titulo="Declaracion del periodo", tipo="declaracion", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id,
        calendario_vencimiento_id=vencimiento.id)
    db.add(tarea)
    db.commit()
    return tarea


def test_listar_muestra_clientes_sin_tarea_y_no_crea_registros(db, mundo):
    filas = servicio.listar(db, mundo.ana, 2026, 8)
    assert {f.cliente_id for f in filas} == {mundo.cliente_ana.id, mundo.cliente_beto.id}
    assert filas[0].estado == "pendiente"
    assert filas[0].version == 0
    assert filas[0].total_pasos == 4
    assert filas[0].pasos["conciliacion"].estado == "no_aplica"
    assert db.query(AvanceMensual).count() == 0
    assert db.query(Tarea).count() == 0


def test_detalle_y_tablero_no_omiten_preparacion_mensual(db, mundo):
    from app.services.tarea_service import marcar_requisitos_listos
    tarea = declaracion(db, mundo)
    with pytest.raises(HTTPException) as error:
        marcar_requisitos_listos(db, tarea.id, mundo.ana)
    assert error.value.status_code == 400
    assert tarea.estado == "pendiente"
    completar(db, mundo)
    actual = marcar_requisitos_listos(db, tarea.id, mundo.ana)
    assert actual.estado == "requisitos_listos"
    assert not actual.declarado


def test_periodos_y_autoria_son_independientes(db, mundo):
    id_cliente = mundo.cliente_ana.id
    agosto = guardar(db, mundo.ana, id_cliente, observacion="Descargados PDF y XML")
    septiembre = servicio.obtener(db, mundo.ana, id_cliente, 2026, 9)
    otro_anio = servicio.obtener(db, mundo.ana, id_cliente, 2025, 8)
    assert agosto.pasos["facturas"].usuario_id == mundo.ana.id
    assert agosto.pasos["facturas"].usuario_nombre == mundo.ana.nombre
    assert agosto.pasos["facturas"].actualizado_en
    assert septiembre.version == otro_anio.version == 0
    assert septiembre.pasos["facturas"].estado == "pendiente"
    assert db.query(Pago).count() == 0
    registros = servicio.historial(db, mundo.ana, id_cliente, 2026, 8)
    assert len(registros) == 1
    assert registros[0].anterior["estado"] == "pendiente"
    assert registros[0].nuevo["observacion"] == "Descargados PDF y XML"


@pytest.mark.parametrize("operacion", ["listar", "obtener", "historial"])
def test_administrador_no_ve_datos_del_negocio(db, mundo, operacion):
    args = (db, mundo.admin, 2026, 8) if operacion == "listar" else (db, mundo.admin, mundo.cliente_ana.id, 2026, 8)
    with pytest.raises(HTTPException) as error:
        getattr(servicio, operacion)(*args)
    assert error.value.status_code == 403


def test_el_equipo_continua_sin_colaboradores_y_los_meses_son_independientes(db, mundo):
    cliente_id = mundo.cliente_ana.id
    guardado = guardar(db, mundo.beto, cliente_id, observacion="Colaboración sin autorización manual")
    assert guardado.aportantes[0].id == mundo.beto.id
    compartido = servicio.colaboradores(db, mundo.gerente, cliente_id, 2026, 8,
        ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=guardado.version))
    assert compartido.colaboradores[0].id == mundo.beto.id
    assert len(servicio.listar(db, mundo.beto, 2026, 8)) == 2
    assert len(servicio.listar(db, mundo.beto, 2026, 9)) == 2
    assert servicio.obtener(db, mundo.beto, cliente_id, 2026, 9).version == 0
    assert servicio.historial(db, mundo.beto, cliente_id, 2026, 9) == []
    with pytest.raises(HTTPException) as error:
        servicio.colaboradores(db, mundo.beto, cliente_id, 2026, 8,
            ColaboradoresActualizar(usuario_ids=[], version=compartido.version))
    assert error.value.status_code == 403
    servicio.colaboradores(db, mundo.gerente, cliente_id, 2026, 8,
        ColaboradoresActualizar(usuario_ids=[], version=compartido.version))
    actual = servicio.obtener(db, mundo.beto, cliente_id, 2026, 8)
    assert actual.pasos["facturas"].usuario_id == mundo.beto.id
    assert [p.id for p in actual.aportantes] == [mundo.beto.id]


def test_no_admite_colaboradores_administradores_o_inactivos(db, mundo):
    for persona in (mundo.admin, mundo.gerente):
        with pytest.raises(HTTPException) as error:
            servicio.colaboradores(db, mundo.gerente, mundo.cliente_ana.id, 2026, 8,
                ColaboradoresActualizar(usuario_ids=[persona.id], version=0))
        assert error.value.status_code == 422
    mundo.beto.activo = False
    db.commit()
    with pytest.raises(HTTPException):
        servicio.colaboradores(db, mundo.gerente, mundo.cliente_ana.id, 2026, 8,
            ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=0))


def test_version_obsoleta_no_sobrescribe_el_trabajo_ni_agrega_historial(db, mundo):
    id_cliente = mundo.cliente_ana.id
    guardar(db, mundo.ana, id_cliente, observacion="Primer registro", version=0)
    with pytest.raises(HTTPException) as error:
        guardar(db, mundo.gerente, id_cliente, estado="pendiente", version=0)
    assert error.value.status_code == 409
    actual = servicio.obtener(db, mundo.ana, id_cliente, 2026, 8)
    assert actual.version == 1
    assert actual.pasos["facturas"].observacion == "Primer registro"
    assert db.query(HistorialAvance).count() == 1


def test_sin_documentos_es_resuelto_y_bloqueo_necesita_motivo(db, mundo):
    with pytest.raises(ValidationError):
        PasoActualizar(paso="ventas", estado="bloqueado", observacion="   ", version=0)
    completar(db, mundo)
    listo = guardar(db, mundo.ana, mundo.cliente_ana.id, "ventas", "sin_documentos", "Revisado, no emitió ventas")
    assert listo.estado == "listo"
    assert listo.completados == 4
    opcional = guardar(db, mundo.ana, mundo.cliente_ana.id, "conciliacion", "en_proceso")
    assert opcional.estado == "en_proceso" and opcional.total_pasos == 5
    bloqueado = guardar(db, mundo.ana, mundo.cliente_ana.id, "conciliacion", "bloqueado", "Falta estado de cuenta")
    assert bloqueado.estado == "bloqueado"


def test_historial_preserva_la_observacion_anterior(db, mundo):
    guardar(db, mundo.ana, mundo.cliente_ana.id, observacion="Primera observacion")
    guardar(db, mundo.gerente, mundo.cliente_ana.id, estado="en_proceso", observacion="Correccion")
    eventos = servicio.historial(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert eventos[0].anterior["observacion"] == "Primera observacion"
    assert eventos[0].nuevo["observacion"] == "Correccion"
    assert eventos[0].usuario_id == mundo.gerente.id


def test_notas_anteriores_se_comparten_sin_convertirse_en_avances(db, mundo):
    tarea = declaracion(db, mundo)
    tarea.paso_compras_subidas = "Hasta agosto"
    db.commit()
    fila = servicio.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    assert fila.notas_anteriores[0].notas == {"Compras": "Hasta agosto"}
    assert fila.pasos["compras"].estado == "pendiente"
    servicio.colaboradores(db, mundo.gerente, mundo.cliente_ana.id, 2026, 8,
        ColaboradoresActualizar(usuario_ids=[mundo.beto.id], version=0))
    compartida = servicio.obtener(db, mundo.beto, mundo.cliente_ana.id, 2026, 8)
    assert compartida.notas_anteriores[0].notas == {"Compras": "Hasta agosto"}
    assert compartida.declaraciones[0].puede_abrir
    assert tarea.paso_compras_subidas == "Hasta agosto"


def test_enviar_revision_no_declara_y_cambio_incompleto_reabre_preparacion(db, mundo):
    tarea = declaracion(db, mundo)
    completar(db, mundo)
    for _ in range(2):
        servicio.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 8)
    db.refresh(tarea)
    assert tarea.estado == "requisitos_listos"
    assert tarea.declarado_en is None
    assert db.query(Notificacion).count() == 1
    guardar(db, mundo.ana, mundo.cliente_ana.id, "compras", "en_proceso", "Falta una factura")
    db.refresh(tarea)
    assert tarea.estado == "en_proceso" and tarea.requisitos_completos_en is None


def test_semestral_exige_los_seis_meses_y_bloquea_edicion_tras_declarar(db, mundo):
    mundo.cliente_ana.regimen_tributario = "rimpe_emprendedor"
    db.commit()
    tarea = declaracion(db, mundo, mes=6, tipo="iva_semestral")
    completar(db, mundo, mes=6)
    with pytest.raises(HTTPException) as error:
        servicio.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 6)
    assert error.value.status_code == 400 and "01/2026" in error.value.detail
    for mes in range(1, 6):
        completar(db, mundo, mes=mes)
    servicio.enviar_revision(db, mundo.ana, mundo.cliente_ana.id, 2026, 6)
    db.refresh(tarea)
    assert tarea.estado == "requisitos_listos"
    from datetime import datetime, timezone
    tarea.declarado_en = datetime.now(timezone.utc)
    tarea.estado = "completada"
    db.commit()
    assert not servicio.obtener(db, mundo.ana, mundo.cliente_ana.id, 2026, 2).editable
    with pytest.raises(HTTPException) as error:
        guardar(db, mundo.ana, mundo.cliente_ana.id, mes=2)
    assert error.value.status_code == 409


def test_listar_no_consulta_relaciones_por_cada_cliente(db, mundo):
    for indice in range(5):
        mundo.cliente(f"Cliente {indice}", f"09999999{indice:02d}001", mundo.ana)
    assert mundo.ana.rol.codigo == "trabajador"
    usuario = mundo.ana
    db.expunge_all()
    consultas = []
    def contar(*args):
        consultas.append(args[2])
    event.listen(db.bind, "before_cursor_execute", contar)
    try:
        filas = servicio.listar(db, usuario, 2026, 8)
        assert len(filas) == 7
        assert len(consultas) == 4
    finally:
        event.remove(db.bind, "before_cursor_execute", contar)


def test_api_valida_permisos_periodo_y_estado_y_devuelve_conflicto(db, mundo):
    sesion = [mundo.ana]
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: sesion[0]
    try:
        with TestClient(app) as cliente:
            ruta = f"/api/v1/avances/{mundo.cliente_ana.id}/2026/8"
            assert cliente.get("/api/v1/avances?anio=2026&mes=13").status_code == 422
            assert cliente.patch(ruta, json={"paso":"ventas", "estado":"inventado", "version":0}).status_code == 422
            assert cliente.patch(ruta, json={"paso":"ventas", "estado":"bloqueado", "version":0}).status_code == 422
            datos = {"paso":"ventas", "estado":"completado", "version":0}
            respuesta = cliente.patch(ruta, json=datos)
            assert respuesta.status_code == 200, respuesta.text
            assert respuesta.json()["pasos"]["ventas"]["usuario_id"] == mundo.ana.id
            assert cliente.patch(ruta, json=datos).status_code == 409
            assert cliente.get(ruta + "/historial").json()[0]["usuario_nombre"] == mundo.ana.nombre
            sesion[0] = mundo.beto
            assert cliente.get(ruta).status_code == 200
            sesion[0] = mundo.admin
            assert cliente.get("/api/v1/avances?anio=2026&mes=8").status_code == 403
    finally:
        app.dependency_overrides.clear()
