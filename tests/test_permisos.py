from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.core.permisos import PERMISOS, puede
from app.main import app
from app.schemas.cliente import ClienteEditar
from app.schemas.dinero import MovimientoCrear
from app.schemas.tarea import TareaCrear
from app.services import cliente_service, dinero_service, tarea_service


def _otorgar(db, usuario, *permisos):
    usuario.permisos = list(permisos)
    db.commit()


def test_quien_puede(mundo, db):
    assert all(puede(mundo.gerente, p) for p in PERMISOS)
    assert not any(puede(mundo.ana, p) for p in PERMISOS)
    _otorgar(db, mundo.ana, "cuadre")
    assert puede(mundo.ana, "cuadre") and not puede(mundo.ana, "cobros")
    # El administrador no maneja el negocio aunque tuviera la marca.
    _otorgar(db, mundo.admin, "cuadre")
    assert not puede(mundo.admin, "cuadre")


@pytest.mark.parametrize("metodo,ruta,permiso", [
    ("GET", "/api/v1/dinero/cuadre", "cuadre"),
    ("POST", "/api/v1/dinero/cuentas", "cuentas"),
    ("PATCH", "/api/v1/dinero/movimientos/{movimiento_id}/anular", "confirmar_pagos"),
    ("GET", "/api/v1/clientes/{cliente_id}/mensualidades/{anio}", "cobros"),
    ("PATCH", "/api/v1/tareas/{tarea_id}/declarar", "declarar"),
    ("PATCH", "/api/v1/clientes/{cliente_id}/reasignar", "reasignar_clientes"),
    ("DELETE", "/api/v1/tareas/{tarea_id}", "eliminar_tareas"),
    ("POST", "/api/v1/categorias-tarea", "plantillas_archivos"),
    ("GET", "/api/v1/archivos", "plantillas_archivos"),
])
def test_cada_ruta_exige_su_permiso(mundo, db, metodo, ruta, permiso):
    encontrada = next(r for r in app.routes if getattr(r, "path", None) == ruta and metodo in r.methods)
    exigencia = next(d.call for d in encontrada.dependant.dependencies if hasattr(d.call, "permiso"))
    assert exigencia.permiso == permiso
    with pytest.raises(HTTPException):
        exigencia(mundo.ana)
    _otorgar(db, mundo.ana, permiso)
    assert exigencia(mundo.ana) is mundo.ana


def test_saldos_y_libro_completo_con_permiso_de_cuadre(db, mundo, cuentas):
    dinero_service.registrar_movimiento(db, MovimientoCrear(
        cuenta_id=cuentas.caja.id, tipo="ingreso", concepto="cobro", monto=Decimal("10")), mundo.gerente)
    assert dinero_service.listar_movimientos(db, mundo.ana) == []
    assert all(c.saldo is None for c in dinero_service.listar_cuentas(db, mundo.ana))
    _otorgar(db, mundo.ana, "cuadre")
    assert len(dinero_service.listar_movimientos(db, mundo.ana)) == 1
    assert all(c.saldo is not None for c in dinero_service.listar_cuentas(db, mundo.ana))


def test_honorarios_solo_con_permiso_y_en_sus_clientes(db, mundo):
    cambio = ClienteEditar(tarifa_mensual=Decimal("30"))
    with pytest.raises(HTTPException):
        cliente_service.editar_cliente(db, mundo.cliente_ana.id, cambio, mundo.ana)
    _otorgar(db, mundo.ana, "cobros")
    assert cliente_service.editar_cliente(db, mundo.cliente_ana.id, cambio, mundo.ana).tarifa_mensual == 30
    with pytest.raises(HTTPException):
        cliente_service.editar_cliente(db, mundo.cliente_beto.id, cambio, mundo.ana)


def test_eliminar_y_reasignar_se_limitan_a_lo_suyo(db, mundo):
    ajena = tarea_service.crear_tarea(db, TareaCrear(titulo="De Beto", usuario_asignado_id=mundo.beto.id), mundo.gerente)
    _otorgar(db, mundo.ana, "eliminar_tareas", "reasignar_clientes")
    with pytest.raises(HTTPException):
        tarea_service.eliminar_tarea(db, ajena.id, mundo.ana)
    with pytest.raises(HTTPException):
        cliente_service.reasignar_cliente(db, mundo.cliente_beto.id, mundo.ana.id, mundo.ana)
    assert cliente_service.reasignar_cliente(
        db, mundo.cliente_ana.id, mundo.beto.id, mundo.ana).usuario_responsable_id == mundo.beto.id
