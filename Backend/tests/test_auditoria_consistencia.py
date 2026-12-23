from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.database import get_db
from app.core.deps import get_current_user
from app.main import app
from app.models.auditoria import Auditoria
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.historial_tarea import HistorialTarea
from app.models.movimiento_dinero import MovimientoDinero
from app.models.notificacion import Notificacion
from app.models.pago import Pago
from app.models.tarea import Tarea
from app.schemas.pago import PagoCrear
from app.schemas.tarea import TareaCrear
from app.services import cliente_service, pago_service, tarea_service


def vencimiento(db, cliente):
    fila = CalendarioVencimientoSRI(cliente_id=cliente.id, tipo_declaracion="iva_mensual",
        periodo_anio=2026, periodo_mes=8, noveno_digito=7, fecha_vencimiento=date(2026, 9, 22))
    db.add(fila); db.commit()
    return fila


def sin_trabajo_parcial(db):
    for modelo in (Tarea, Pago, MovimientoDinero, HistorialTarea, Notificacion):
        assert db.query(modelo).count() == 0


@pytest.mark.parametrize("destino", ["admin", "inactivo", "inexistente"])
def test_reasignar_cliente_rechaza_destino_invalido_sin_cambiar_responsable(db, mundo, destino):
    if destino == "inactivo":
        mundo.beto.activo = False; db.commit()
    nuevo_id = mundo.admin.id if destino == "admin" else mundo.beto.id if destino == "inactivo" else 99999
    with pytest.raises(HTTPException) as error:
        cliente_service.reasignar_cliente(db, mundo.cliente_ana.id, nuevo_id, mundo.gerente)
    assert error.value.status_code == (404 if destino == "inexistente" else 400)
    db.refresh(mundo.cliente_ana)
    assert mundo.cliente_ana.usuario_responsable_id == mundo.ana.id
    assert db.query(Auditoria).count() == 0


@pytest.mark.parametrize("destino", ["beto", "gerente"])
def test_reasignar_cliente_admite_personal_de_negocio_activo(db, mundo, destino):
    persona = getattr(mundo, destino)
    actual = cliente_service.reasignar_cliente(db, mundo.cliente_ana.id, persona.id, mundo.gerente)
    assert actual.usuario_responsable_id == persona.id
    assert db.query(Auditoria).one().registro_id == actual.id


def test_una_trabajadora_no_puede_reasignar_clientes_desde_el_servicio(db, mundo):
    with pytest.raises(HTTPException) as error:
        cliente_service.reasignar_cliente(db, mundo.cliente_ana.id, mundo.beto.id, mundo.ana)
    assert error.value.status_code == 403
    assert mundo.cliente_ana.usuario_responsable_id == mundo.ana.id


@pytest.mark.parametrize("asignar_a_si_misma", [False, True])
def test_preparar_declaracion_ajena_no_permite_crear_cobros_por_alta(db, mundo, asignar_a_si_misma):
    datos = TareaCrear(titulo="Preparación compartida", tipo="declaracion", cliente_id=mundo.cliente_ana.id,
        monto="25", usuario_asignado_id=mundo.beto.id if asignar_a_si_misma else None)
    with pytest.raises(HTTPException) as error:
        tarea_service.crear_tarea(db, datos, mundo.beto)
    assert error.value.status_code == 403
    sin_trabajo_parcial(db)
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Solo preparar", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id), mundo.beto)
    assert tarea.usuario_asignado_id == mundo.ana.id
    assert db.query(Pago).count() == 0


@pytest.mark.parametrize("actor", ["ana", "gerente"])
def test_cobro_al_crear_declaracion_conserva_personas_autorizadas(db, mundo, actor):
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Declaración con cobro", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id, monto="25.50"), getattr(mundo, actor))
    pago = db.query(Pago).one()
    assert pago.tarea_id == tarea.id and pago.monto == Decimal("25.50")
    assert tarea.usuario_asignado_id == mundo.ana.id


def test_otro_servicio_propio_conserva_su_ingreso_automatico(db, mundo, cuentas):
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Servicio propio", tipo="otro", monto="0.50"), mundo.ana)
    movimiento = db.query(MovimientoDinero).one()
    assert tarea.estado == "completada"
    assert movimiento.monto == Decimal("0.50") and movimiento.responsable_id == mundo.ana.id
    assert movimiento.cuenta_id == cuentas.caja.id


@pytest.mark.parametrize("monto", ["-5", "0", "NaN", "Infinity", "-Infinity", "1.001", "100000000"])
@pytest.mark.parametrize("esquema", [TareaCrear, PagoCrear])
def test_esquemas_rechazan_montos_imposibles_antes_de_persistir(monto, esquema):
    datos = {"monto": monto}
    if esquema is TareaCrear:
        datos["titulo"] = "Servicio"
    with pytest.raises(ValidationError):
        esquema(**datos)


@pytest.mark.parametrize("monto", ["-5", "0", "NaN", "Infinity", "-Infinity"])
def test_el_servicio_de_tareas_revalida_importe_sin_caja_negativa(db, mundo, monto):
    # También protege llamadas internas que omitan la validación de Pydantic.
    datos = TareaCrear.model_construct(titulo="Importe inválido", tipo="otro", monto=Decimal(monto))
    with pytest.raises(HTTPException) as error:
        tarea_service.crear_tarea(db, datos, mundo.ana)
    assert error.value.status_code == 400
    sin_trabajo_parcial(db)


@pytest.mark.parametrize("monto", ["-5", "0", "NaN", "Infinity", "-Infinity"])
def test_el_servicio_de_pagos_revalida_importe(db, mundo, monto):
    tarea = tarea_service.crear_tarea(db, TareaCrear(titulo="Declaración", tipo="declaracion",
        cliente_id=mundo.cliente_ana.id), mundo.ana)
    with pytest.raises(HTTPException) as error:
        pago_service.crear_pago_para_tarea(db, tarea.id, Decimal(monto), mundo.ana)
    assert error.value.status_code == 400
    assert db.query(Pago).count() == db.query(MovimientoDinero).count() == 0


@pytest.mark.parametrize("caso", ["cliente_ajeno", "tipo_privado", "sin_cliente", "inexistente"])
def test_alta_no_admite_vencimientos_inconsistentes(db, mundo, caso):
    fila = vencimiento(db, mundo.cliente_beto if caso == "cliente_ajeno" else mundo.cliente_ana)
    datos = TareaCrear(titulo="Vínculo incorrecto", tipo="otro" if caso in ("tipo_privado", "sin_cliente") else "declaracion",
        cliente_id=None if caso == "sin_cliente" else mundo.cliente_ana.id,
        calendario_vencimiento_id=99999 if caso == "inexistente" else fila.id)
    with pytest.raises(HTTPException) as error:
        tarea_service.crear_tarea(db, datos, mundo.ana)
    assert error.value.status_code == (404 if caso == "inexistente" else 400)
    sin_trabajo_parcial(db)


def test_alta_y_calendario_conservan_una_sola_declaracion_compartida(db, mundo):
    fila = vencimiento(db, mundo.cliente_ana)
    datos = TareaCrear(titulo="Preparación compartida", tipo="declaracion", cliente_id=mundo.cliente_ana.id,
        calendario_vencimiento_id=fila.id)
    primera = tarea_service.crear_tarea(db, datos, mundo.beto)
    assert tarea_service.crear_tarea(db, datos, mundo.ana).id == primera.id
    assert tarea_service.crear_tarea_desde_vencimiento(db, fila.id, mundo.beto).id == primera.id
    assert db.query(Tarea).count() == 1
    assert db.query(Pago).count() == 0


def test_calendario_no_devuelve_una_tarea_privada_historica_mal_vinculada(db, mundo):
    fila = vencimiento(db, mundo.cliente_beto)
    tarea = Tarea(titulo="Privada", tipo="otro", cliente_id=mundo.cliente_ana.id,
        usuario_asignado_id=mundo.ana.id, asignado_por_id=mundo.gerente.id, calendario_vencimiento_id=fila.id)
    db.add(tarea); db.commit()
    with pytest.raises(HTTPException) as error:
        tarea_service.crear_tarea_desde_vencimiento(db, fila.id, mundo.beto)
    assert error.value.status_code == 403
    with pytest.raises(HTTPException) as error:
        tarea_service.crear_tarea_desde_vencimiento(db, fila.id, mundo.gerente)
    assert error.value.status_code == 409
    with pytest.raises(HTTPException) as error:
        tarea_service._crear_tarea_de_vencimiento(db, fila, mundo.cliente_beto, mundo.beto, mundo.gerente.id, "Prueba")
    assert error.value.status_code == 409
    assert db.query(Tarea).count() == 1


def test_api_rechaza_cobro_ajeno_e_importe_invalido_sin_trabajo_parcial(db, mundo):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: mundo.beto
    try:
        with TestClient(app) as cliente:
            datos = {"titulo": "Preparación", "tipo": "declaracion", "cliente_id": mundo.cliente_ana.id, "monto": "25"}
            assert cliente.post("/api/v1/tareas", json=datos).status_code == 403
            sin_trabajo_parcial(db)
            datos.update(tipo="otro", cliente_id=mundo.cliente_beto.id, monto="-5")
            assert cliente.post("/api/v1/tareas", json=datos).status_code == 422
            sin_trabajo_parcial(db)
    finally:
        app.dependency_overrides.clear()
