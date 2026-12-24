from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.fechas import hoy_ecuador
from app.models.auditoria import Auditoria
from app.schemas.dinero import CuadreGuardar, MovimientoCrear
from app.services import cuadre_service, dinero_service


def _movimiento(db, mundo, cuenta, tipo, monto, fecha):
    concepto = "cobro" if tipo == "ingreso" else "gasto"
    return dinero_service.registrar_movimiento(db, MovimientoCrear(
        cuenta_id=cuenta.id, tipo=tipo, concepto=concepto, monto=Decimal(monto), fecha=fecha), mundo.gerente)


def _de(dia, cuenta):
    return next(c for c in dia.cuentas if c.cuenta_id == cuenta.id)


def test_el_dia_parte_del_saldo_anterior_e_ignora_dias_posteriores_y_anulados(db, mundo, cuentas):
    hoy = hoy_ecuador()
    ayer = hoy - timedelta(days=1)
    _movimiento(db, mundo, cuentas.pichincha, "ingreso", "50.00", ayer)
    _movimiento(db, mundo, cuentas.pichincha, "egreso", "20.00", hoy)
    anulado = _movimiento(db, mundo, cuentas.pichincha, "ingreso", "999.00", hoy)
    dinero_service.anular_movimiento(db, anulado.id, "error de digitación", mundo.gerente)

    banco = _de(cuadre_service.obtener_dia(db, hoy), cuentas.pichincha)
    assert (banco.saldo_anterior, banco.ingresos, banco.egresos, banco.saldo_sistema) == (150, 0, 20, 130)
    assert _de(cuadre_service.obtener_dia(db, ayer), cuentas.pichincha).saldo_sistema == 150


def test_guardar_registra_diferencia_y_avisa_si_el_dia_cambia_despues(db, mundo, cuentas):
    hoy = hoy_ecuador()
    with pytest.raises(HTTPException):  # diferencia sin explicación
        cuadre_service.guardar(db, hoy, cuentas.pichincha.id, CuadreGuardar(saldo_contado="90"), mundo.gerente)

    for contado, nota in (("90", "Faltan $10"), ("100", None)):
        dia = cuadre_service.guardar(
            db, hoy, cuentas.pichincha.id, CuadreGuardar(saldo_contado=contado, observacion=nota), mundo.gerente)
    registro = _de(dia, cuentas.pichincha).cuadre
    assert registro.diferencia == 0 and not registro.desactualizado
    assert [a.accion for a in db.query(Auditoria).filter_by(tabla_afectada="cuadres_caja")] == ["crear", "editar"]

    _movimiento(db, mundo, cuentas.pichincha, "ingreso", "5.00", hoy)
    assert _de(cuadre_service.obtener_dia(db, hoy), cuentas.pichincha).cuadre.desactualizado


def test_no_se_cuadra_el_futuro(db, mundo, cuentas):
    with pytest.raises(HTTPException):
        cuadre_service.obtener_dia(db, hoy_ecuador() + timedelta(days=1))


def test_solo_el_gerente_accede_por_la_api():
    from app.core.deps import requerir_gerente
    from app.main import app

    rutas = [r for r in app.routes if getattr(r, "path", "").startswith("/api/v1/dinero/cuadre")]
    assert len(rutas) == 2
    for ruta in rutas:
        assert requerir_gerente in [d.call for d in ruta.dependant.dependencies]
