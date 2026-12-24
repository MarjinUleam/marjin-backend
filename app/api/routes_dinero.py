from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.models.usuario import Usuario
from app.schemas.dinero import (
    CuadreDia,
    CuadreGuardar,
    CuentaCrear,
    CuentaEditar,
    CuentaRespuesta,
    MovimientoAnular,
    MovimientoCrear,
    MovimientoRespuesta,
    TransferenciaCrear,
)
from app.services import cuadre_service, dinero_service

# El dinero lo manejan el Gerente y las trabajadoras (el servicio rechaza al
# Administrador). Administrar las cuentas y anular movimientos es del Gerente.
router = APIRouter(prefix="/api/v1/dinero", tags=["Dinero"])


@router.get("/cuentas", response_model=list[CuentaRespuesta])
def listar_cuentas(
    solo_activas: bool = False, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)
):
    return dinero_service.listar_cuentas(db, usuario, solo_activas)


@router.post("/cuentas", response_model=CuentaRespuesta, status_code=201)
def crear_cuenta(datos: CuentaCrear, db: Session = Depends(get_db), usuario: Usuario = Depends(requerir_permiso("cuentas"))):
    return dinero_service.crear_cuenta(db, datos, usuario)


@router.put("/cuentas/{cuenta_id}", response_model=CuentaRespuesta)
def editar_cuenta(
    cuenta_id: int, datos: CuentaEditar, db: Session = Depends(get_db), usuario: Usuario = Depends(requerir_permiso("cuentas"))
):
    return dinero_service.editar_cuenta(db, cuenta_id, datos, usuario)


@router.get("/cuadre", response_model=CuadreDia)
def obtener_cuadre(fecha: date, db: Session = Depends(get_db), usuario: Usuario = Depends(requerir_permiso("cuadre"))):
    return cuadre_service.obtener_dia(db, fecha)


@router.put("/cuadre/{fecha}/{cuenta_id}", response_model=CuadreDia)
def guardar_cuadre(
    fecha: date,
    cuenta_id: int,
    datos: CuadreGuardar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_permiso("cuadre")),
):
    return cuadre_service.guardar(db, fecha, cuenta_id, datos, usuario)


@router.get("/movimientos", response_model=list[MovimientoRespuesta])
def listar_movimientos(
    cuenta_id: int | None = None,
    tipo: str | None = None,
    concepto: str | None = None,
    responsable_id: int | None = None,
    cliente_id: int | None = None,
    tarea_id: int | None = None,
    pago_id: int | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    incluir_anulados: bool = True,
    limite: int = 500,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return dinero_service.listar_movimientos(
        db,
        usuario,
        cuenta_id=cuenta_id,
        tipo=tipo,
        concepto=concepto,
        responsable_id=responsable_id,
        cliente_id=cliente_id,
        tarea_id=tarea_id,
        pago_id=pago_id,
        desde=desde,
        hasta=hasta,
        incluir_anulados=incluir_anulados,
        limite=limite,
    )


@router.post("/movimientos", response_model=MovimientoRespuesta, status_code=201)
def registrar_movimiento(
    datos: MovimientoCrear, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)
):
    return dinero_service.registrar_movimiento(db, datos, usuario)


@router.post("/transferencias", response_model=list[MovimientoRespuesta], status_code=201)
def registrar_transferencia(
    datos: TransferenciaCrear, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)
):
    """Mueve dinero entre dos cuentas (ej. un cliente que deposita: sale del banco y entra a la Caja): devuelve el egreso y el ingreso."""
    return dinero_service.registrar_transferencia(db, datos, usuario)


@router.patch("/movimientos/{movimiento_id}/anular", response_model=MovimientoRespuesta)
def anular_movimiento(
    movimiento_id: int,
    datos: MovimientoAnular,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(requerir_permiso("confirmar_pagos")),
):
    return dinero_service.anular_movimiento(db, movimiento_id, datos.motivo, usuario)
