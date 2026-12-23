from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.categoria_tarea import CategoriaTarea
from app.models.tarea import Tarea
from app.services import pago_service


def _tarea(db, m, *, categoria=None):
    tarea = Tarea(
        titulo="Tarea de prueba",
        cliente_id=m.cliente_ana.id,
        usuario_asignado_id=m.ana.id,
        asignado_por_id=m.gerente.id,
        categoria_id=categoria.id if categoria else None,
    )
    db.add(tarea)
    db.commit()
    db.refresh(tarea)
    return tarea


def _categoria(db, nombre, **extra):
    categoria = CategoriaTarea(nombre=nombre, **extra)
    db.add(categoria)
    db.commit()
    db.refresh(categoria)
    return categoria


def _pago_pendiente(db, m, tarea):
    respuesta = pago_service.crear_pago_para_tarea(db, tarea.id, Decimal("0.50"), m.gerente)
    return respuesta.id


@pytest.mark.parametrize("requiere", [None, True, False])
def test_gerente_puede_confirmar_pago_fisico_sin_adjunto(db, mundo, requiere):
    categoria = None if requiere is None else _categoria(db, "Servicio", requiere_comprobante=requiere)
    tarea = _tarea(db, mundo, categoria=categoria)
    pago_id = _pago_pendiente(db, mundo, tarea)
    resultado = pago_service.marcar_pago(db, pago_id, "pagado", mundo.gerente)
    assert resultado.estado == "pagado"
    assert resultado.marcado_por_id == mundo.gerente.id
    assert resultado.fecha_pago is not None
    assert resultado.comprobantes == []


def test_con_comprobante_si_se_puede_marcar_pagado(db, mundo):
    tarea = _tarea(db, mundo)
    pago_id = _pago_pendiente(db, mundo, tarea)
    pago_service.subir_comprobante(db, pago_id, "/uploads/comprobante.jpg", mundo.ana)
    resultado = pago_service.marcar_pago(db, pago_id, "pagado", mundo.gerente)
    assert resultado.estado == "pagado"


def test_una_tarea_frecuente_sin_comprobante_no_lo_exige(db, mundo):
    """Para trámites chicos (ej. "Retiro" a $0.50): se cuadran con el conteo físico de Caja, no con un comprobante."""
    categoria = _categoria(db, "Retiro", requiere_comprobante=False)
    tarea = _tarea(db, mundo, categoria=categoria)
    pago_id = _pago_pendiente(db, mundo, tarea)
    resultado = pago_service.marcar_pago(db, pago_id, "pagado", mundo.gerente)
    assert resultado.estado == "pagado"


@pytest.mark.parametrize("requiere", [None, True, False])
def test_solo_el_gerente_marca_pagado_sin_comprobante(db, mundo, requiere):
    categoria = None if requiere is None else _categoria(db, "Servicio", requiere_comprobante=requiere)
    tarea = _tarea(db, mundo, categoria=categoria)
    pago_id = _pago_pendiente(db, mundo, tarea)
    with pytest.raises(HTTPException) as error:
        pago_service.marcar_pago(db, pago_id, "pagado", mundo.ana)
    assert error.value.status_code == 403


def test_confirmar_pago_fisico_no_duplica_su_ingreso_en_caja(db, mundo, cuentas):
    from app.models.movimiento_dinero import MovimientoDinero
    from app.schemas.dinero import ReciboCrear
    tarea = _tarea(db, mundo)
    pago_id = _pago_pendiente(db, mundo, tarea)
    pago_service.registrar_recibo(db, pago_id,
        ReciboCrear(cuenta_id=cuentas.caja.id, monto=Decimal("0.50")), mundo.ana)
    for _ in range(2):
        resultado = pago_service.marcar_pago(db, pago_id, "pagado", mundo.gerente)
        assert resultado.total_recibido == Decimal("0.50")
    assert db.query(MovimientoDinero).filter_by(pago_id=pago_id).count() == 1
