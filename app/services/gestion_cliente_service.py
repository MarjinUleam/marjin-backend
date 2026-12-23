from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import IntegrityError
from app.models.auditoria import Auditoria
from app.models.cliente import Cliente
from app.models.gestion_cliente import NotaCliente, CargoMensual, ReciboMensual
from app.models.movimiento_dinero import MovimientoDinero
from app.services.cliente_service import obtener_cliente_o_404
from app.services.dinero_service import _cuenta_activa_o_400


def notas(db, usuario, cliente_id):
    obtener_cliente_o_404(db, cliente_id, usuario)
    return db.query(NotaCliente).options(joinedload(NotaCliente.autor)).filter_by(cliente_id=cliente_id).order_by(NotaCliente.id.desc()).all()


def agregar_nota(db, usuario, cliente_id, datos):
    obtener_cliente_o_404(db, cliente_id, usuario)
    nota = NotaCliente(cliente_id=cliente_id, autor_id=usuario.id, contenido=datos.contenido)
    db.add(nota)
    db.commit()
    db.refresh(nota)
    return nota


def _periodo(anio, mes=1):
    if not 2000 <= anio <= 2100 or not 1 <= mes <= 12:
        raise HTTPException(422, "Período inválido")


def _bloquear_cliente(db, usuario, cliente_id, anio, mes):
    _periodo(anio, mes)
    cliente = obtener_cliente_o_404(db, cliente_id, usuario)
    db.query(Cliente.id).filter_by(id=cliente_id).with_for_update().one()
    if cliente.inicio_servicio and date(anio, mes, 1) < cliente.inicio_servicio.replace(day=1):
        raise HTTPException(400, "Este período es anterior al inicio del servicio")
    return cliente


def cobros_anuales(db, usuario, cliente_id, anio):
    _periodo(anio)
    cliente = obtener_cliente_o_404(db, cliente_id, usuario)
    cargos = {c.mes: c for c in db.query(CargoMensual).filter_by(cliente_id=cliente_id, anio=anio).all()}
    recibos = db.query(ReciboMensual).join(CargoMensual).options(
        joinedload(ReciboMensual.movimiento).joinedload(MovimientoDinero.cuenta),
        joinedload(ReciboMensual.movimiento).joinedload(MovimientoDinero.responsable)
    ).filter(CargoMensual.cliente_id == cliente_id, CargoMensual.anio == anio).order_by(ReciboMensual.id).all()
    resultado = []
    for mes in range(1, 13):
        cargo = cargos.get(mes)
        del_mes = [r for r in recibos if cargo and r.cargo_id == cargo.id]
        total = sum((r.movimiento.monto for r in del_mes if not r.movimiento.anulado), Decimal("0"))
        monto = cargo.monto if cargo else None
        anterior = cliente.inicio_servicio and date(anio, mes, 1) < cliente.inicio_servicio.replace(day=1)
        estado = "anterior" if anterior and not cargo else "sin_importe" if monto is None else "pagado" if total >= monto else "parcial" if total else "pendiente"
        resultado.append(dict(mes=mes, monto=monto, recibido=total, saldo=max(monto-total, Decimal("0")) if monto is not None else None, estado=estado,
            recibos=[dict(id=r.id, movimiento_id=r.movimiento_id, monto=r.movimiento.monto, fecha=r.movimiento.fecha,
                cuenta=r.movimiento.cuenta_nombre, medio="Efectivo" if r.movimiento.cuenta.tipo == "caja" else "Transferencia",
                recibido_por=r.movimiento.responsable_nombre, anulado=r.movimiento.anulado) for r in del_mes]))
    return resultado


def definir_cargo(db, usuario, cliente_id, anio, mes, datos):
    _bloquear_cliente(db, usuario, cliente_id, anio, mes)
    cargo = db.query(CargoMensual).filter_by(cliente_id=cliente_id, anio=anio, mes=mes).first()
    if cargo is None:
        cargo = CargoMensual(cliente_id=cliente_id, anio=anio, mes=mes, monto=datos.monto)
        db.add(cargo)
    else:
        recibido = sum((r.movimiento.monto for r in db.query(ReciboMensual).filter_by(cargo_id=cargo.id).all() if not r.movimiento.anulado), Decimal("0"))
        if datos.monto < recibido:
            raise HTTPException(400, "El importe no puede ser menor al dinero recibido")
        cargo.monto = datos.monto
    db.add(Auditoria(usuario_id=usuario.id, accion="definir", tabla_afectada="cargos_mensuales", registro_id=cliente_id,
        detalle=f"Importe {mes:02}/{anio}: {datos.monto}"))
    db.commit()
    return {"guardado": True}


def registrar_cobro(db, usuario, cliente_id, anio, mes, datos):
    _bloquear_cliente(db, usuario, cliente_id, anio, mes)
    if datos.fecha > date.today():
        raise HTTPException(400, "La fecha de recepción no puede estar en el futuro")
    existente = db.query(ReciboMensual).filter_by(solicitud_id=str(datos.solicitud_id)).first()
    cargo = db.query(CargoMensual).filter_by(cliente_id=cliente_id, anio=anio, mes=mes).first()
    if existente:
        m = existente.movimiento
        if not cargo or existente.cargo_id != cargo.id or m.cuenta_id != datos.cuenta_id or m.monto != datos.monto or m.fecha != datos.fecha:
            raise HTTPException(409, "Esta solicitud ya corresponde a otro cobro")
        return {"movimiento_id": m.id}
    cuenta = _cuenta_activa_o_400(db, datos.cuenta_id)
    if cargo is None:
        cargo = CargoMensual(cliente_id=cliente_id, anio=anio, mes=mes, monto=datos.importe_mes)
        db.add(cargo)
        db.flush()
    elif cargo.monto != datos.importe_mes:
        raise HTTPException(409, "El importe del mes cambió; vuelve a abrirlo")
    total = sum((r.movimiento.monto for r in db.query(ReciboMensual).filter_by(cargo_id=cargo.id).all() if not r.movimiento.anulado), Decimal("0"))
    if total + datos.monto > cargo.monto:
        raise HTTPException(400, "El cobro supera el saldo del mes; registra los otros meses por separado")
    movimiento = MovimientoDinero(cuenta_id=cuenta.id, cliente_id=cliente_id, tipo="ingreso", concepto="cobro", monto=datos.monto,
        fecha=datos.fecha, responsable_id=usuario.id, registrado_por_id=usuario.id,
        observacion=f"Honorarios {mes:02}/{anio}" + (f" — {datos.observacion.strip()}" if datos.observacion else ""))
    db.add(movimiento)
    db.flush()
    db.add(ReciboMensual(cargo_id=cargo.id, movimiento_id=movimiento.id, solicitud_id=str(datos.solicitud_id)))
    db.add(Auditoria(usuario_id=usuario.id, accion="cobrar", tabla_afectada="movimientos_dinero", registro_id=movimiento.id,
        detalle=f"Cobro mensual {mes:02}/{anio}: {datos.monto}"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "El cobro ya se procesó; vuelve a consultar el mes")
    return {"movimiento_id": movimiento.id}
