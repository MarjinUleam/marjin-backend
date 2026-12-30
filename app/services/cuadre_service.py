"""Cuadre diario: lo que se contó en caja y bancos frente a lo que dice el libro."""
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.fechas import FECHA_MINIMA, hoy_ecuador
from app.models.auditoria import Auditoria
from app.models.cuadre_caja import CuadreCaja
from app.models.cuenta_dinero import CuentaDinero
from app.models.movimiento_dinero import MovimientoDinero
from app.models.usuario import Usuario
from app.schemas.dinero import CuadreCuenta, CuadreDia, CuadreGuardar, CuadreRegistro

CERO = Decimal("0")


def _validar_fecha(fecha: date) -> None:
    if fecha > hoy_ecuador():
        raise HTTPException(400, "No se puede cuadrar un día que todavía no llega")
    if fecha < FECHA_MINIMA:
        raise HTTPException(400, "Revisa el año de la fecha")


def _sumas(db: Session, *condiciones) -> dict[tuple[int, str], Decimal]:
    """Total de movimientos vigentes por (cuenta, tipo)."""
    filas = (
        db.query(MovimientoDinero.cuenta_id, MovimientoDinero.tipo, func.sum(MovimientoDinero.monto))
        .filter(MovimientoDinero.anulado.is_(False), *condiciones)
        .group_by(MovimientoDinero.cuenta_id, MovimientoDinero.tipo)
        .all()
    )
    return {(cuenta_id, tipo): Decimal(str(total)) for cuenta_id, tipo, total in filas}


def _registro(cuadre: CuadreCaja, saldo_actual: Decimal) -> CuadreRegistro:
    sistema, contado = Decimal(str(cuadre.saldo_sistema)), Decimal(str(cuadre.saldo_contado))
    return CuadreRegistro(
        saldo_sistema=sistema,
        saldo_contado=contado,
        diferencia=contado - sistema,
        observacion=cuadre.observacion,
        registrado_por_nombre=cuadre.registrado_por.nombre if cuadre.registrado_por else None,
        actualizado_en=cuadre.actualizado_en,
        # Se anotaron o anularon movimientos de ese día después de cuadrar.
        desactualizado=sistema != saldo_actual,
    )


def obtener_dia(db: Session, fecha: date) -> CuadreDia:
    """Solo el Gerente (se valida en el router)."""
    _validar_fecha(fecha)
    antes = _sumas(db, MovimientoDinero.fecha < fecha)
    del_dia = _sumas(db, MovimientoDinero.fecha == fecha)
    cuadres = {c.cuenta_id: c for c in db.query(CuadreCaja).filter(CuadreCaja.fecha == fecha)}

    cuentas = []
    orden = (CuentaDinero.tipo != "caja", CuentaDinero.nombre)
    for cuenta in db.query(CuentaDinero).order_by(*orden):
        anterior = (Decimal(str(cuenta.saldo_inicial or 0))
                    + antes.get((cuenta.id, "ingreso"), CERO) - antes.get((cuenta.id, "egreso"), CERO))
        ingresos = del_dia.get((cuenta.id, "ingreso"), CERO)
        egresos = del_dia.get((cuenta.id, "egreso"), CERO)
        saldo = anterior + ingresos - egresos
        cuadre = cuadres.get(cuenta.id)
        # Una cuenta desactivada solo aparece si ese día todavía tenía algo que cuadrar.
        if not cuenta.activa and cuadre is None and not (saldo or ingresos or egresos):
            continue
        cuentas.append(CuadreCuenta(
            cuenta_id=cuenta.id, nombre=cuenta.nombre, tipo=cuenta.tipo,
            saldo_anterior=anterior, ingresos=ingresos, egresos=egresos, saldo_sistema=saldo,
            cuadre=_registro(cuadre, saldo) if cuadre else None,
        ))
    return CuadreDia(fecha=fecha, cuentas=cuentas)


def guardar(db: Session, fecha: date, cuenta_id: int, datos: CuadreGuardar, usuario: Usuario) -> CuadreDia:
    """Solo el Gerente (se valida en el router)."""
    # El saldo del sistema lo calcula el servidor: no se confía en el que envíe el cliente.
    cuenta = next((c for c in obtener_dia(db, fecha).cuentas if c.cuenta_id == cuenta_id), None)
    if cuenta is None:
        raise HTTPException(404, "Cuenta no encontrada")
    if cuenta.tipo == "caja" and datos.saldo_contado < 0:
        raise HTTPException(400, "El efectivo contado en caja no puede ser negativo")
    observacion = (datos.observacion or "").strip() or None
    diferencia = datos.saldo_contado - cuenta.saldo_sistema
    if diferencia and not observacion:
        raise HTTPException(400, "Hay una diferencia: anota en la observación a qué se debe")

    cuadre = db.query(CuadreCaja).filter_by(cuenta_id=cuenta_id, fecha=fecha).first()
    accion = "editar" if cuadre else "crear"
    if cuadre is None:
        cuadre = CuadreCaja(cuenta_id=cuenta_id, fecha=fecha)
        db.add(cuadre)
    cuadre.saldo_sistema = cuenta.saldo_sistema
    cuadre.saldo_contado = datos.saldo_contado
    cuadre.observacion = observacion
    cuadre.registrado_por_id = usuario.id
    cuadre.actualizado_en = datetime.now(timezone.utc)
    db.flush()
    db.add(Auditoria(
        usuario_id=usuario.id, accion=accion, tabla_afectada="cuadres_caja", registro_id=cuadre.id,
        detalle=(f'Cuadre de "{cuenta.nombre}" del {fecha:%d/%m/%Y}: sistema ${cuenta.saldo_sistema:.2f}, '
                 f"contado ${datos.saldo_contado:.2f}, diferencia ${diferencia:.2f}"),
    ))
    db.commit()
    return obtener_dia(db, fecha)
