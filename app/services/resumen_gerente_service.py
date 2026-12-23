"""Resumen de cobros: previsión, recepción de dinero y obligaciones definidas."""
import calendar
from datetime import date, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app.models.auditoria import Auditoria
from app.models.cliente import Cliente
from app.models.cuenta_dinero import CuentaDinero
from app.models.gestion_cliente import CargoMensual, ReciboMensual
from app.models.movimiento_dinero import MovimientoDinero as Movimiento
from app.models.pago import Pago
from app.models.tarea import Tarea

CERO = Decimal("0.00")


def _gerente(usuario):
    if usuario.rol.codigo != "gerente":
        raise HTTPException(403, "Este resumen es exclusivo de la gerente")


def _fechas(anio, mes):
    if not 2000 <= anio <= 2100 or not 1 <= mes <= 12:
        raise HTTPException(422, "Período inválido")
    inicio = date(anio, mes, 1)
    fin = date(anio, mes, calendar.monthrange(anio, mes)[1])
    return inicio, fin, min(fin, date.today())


def _fecha_local(instante):
    if instante is None:
        return None
    if instante.tzinfo is not None:
        instante = instante.astimezone(timezone(timedelta(hours=-5)))
    return instante.date()


def _ficha(cliente):
    return {"cliente_id": cliente.id, "cliente_nombre": cliente.nombre_cliente,
            "documento": cliente.ruc_cedula}


def _candidatos(clientes, cargos, inicio):
    definidos = {c.cliente_id for c in cargos if (c.anio, c.mes) == (inicio.year, inicio.month)}
    preparados, incompletos = [], []
    for c in clientes:
        if not c.activo or c.id in definidos or (c.inicio_servicio and c.inicio_servicio.replace(day=1) > inicio):
            continue
        if c.inicio_servicio is None or c.tarifa_mensual is None:
            incompletos.append({**_ficha(c), "falta_inicio": c.inicio_servicio is None,
                               "falta_honorarios": c.tarifa_mensual is None})
        else:
            preparados.append({**_ficha(c), "monto": c.tarifa_mensual})
    return preparados, incompletos


def resumen(db, usuario, anio, mes, buscar="", pagina=1, origen="honorarios"):
    _gerente(usuario)
    if origen not in ("honorarios", "extras"):
        raise HTTPException(422, "Tipo de cobro inválido")
    mensual = origen == "honorarios"
    inicio, fin, corte = _fechas(anio, mes)
    if pagina < 1:
        raise HTTPException(422, "Página inválida")
    clientes = db.query(Cliente).order_by(Cliente.nombre_cliente, Cliente.id).all()
    por_id = {c.id: c for c in clientes}
    periodo = anio * 12 + mes
    hasta = corte.year * 12 + corte.month
    cargos = db.query(CargoMensual).filter(or_(
        CargoMensual.anio * 12 + CargoMensual.mes <= hasta,
        CargoMensual.anio * 12 + CargoMensual.mes == periodo,
    )).all()
    por_preparar, por_configurar = _candidatos(clientes, cargos, inicio)
    if not mensual:
        por_preparar, por_configurar = [], []
    recibidos_cargos = {r[0]: r[1] for r in db.query(
        ReciboMensual.cargo_id, func.sum(Movimiento.monto)
    ).join(Movimiento, Movimiento.id == ReciboMensual.movimiento_id).filter(
        Movimiento.anulado.is_(False), Movimiento.fecha <= corte,
    ).group_by(ReciboMensual.cargo_id).all()}

    # Un movimiento vinculado a una mensualidad nunca se vuelve a sumar como tarea.
    es_mensualidad = db.query(ReciboMensual.id).filter(ReciboMensual.movimiento_id == Movimiento.id).exists()
    recibidos_pagos = {r[0]: r[1] for r in db.query(
        Movimiento.pago_id, func.sum(Movimiento.monto)
    ).filter(Movimiento.pago_id.is_not(None), Movimiento.concepto == "cobro",
        Movimiento.tipo == "ingreso", Movimiento.anulado.is_(False),
        Movimiento.fecha <= corte, ~es_mensualidad,
    ).group_by(Movimiento.pago_id).all()}

    previsto_honorarios = sum((c.monto for c in cargos if mensual and (c.anio, c.mes) == (anio, mes)), CERO)
    previsto_honorarios += sum((c["monto"] for c in por_preparar), CERO)
    previsto_tareas = CERO
    deudores, por_conciliar = {}, []

    def agregar(cliente_id, tipo, detalle):
        cliente = por_id.get(cliente_id)
        ficha = _ficha(cliente) if cliente else {"cliente_id": None, "cliente_nombre": "Sin cliente registrado", "documento": None}
        fila = deudores.setdefault(cliente_id, {**ficha, "honorarios": CERO, "tareas": CERO, "total": CERO, "detalle": []})
        fila[tipo] += detalle["saldo"]
        fila["total"] += detalle["saldo"]
        fila["detalle"].append({"tipo": tipo, **detalle})

    for cargo in cargos:
        if not mensual:
            break
        if cargo.anio * 12 + cargo.mes > hasta:
            continue
        recibido = recibidos_cargos.get(cargo.id, CERO)
        saldo = max(cargo.monto - recibido, CERO)
        if saldo:
            agregar(cargo.cliente_id, "honorarios", {"anio": cargo.anio, "mes": cargo.mes,
                "titulo": f"Honorarios {cargo.mes:02}/{cargo.anio}", "monto": cargo.monto,
                "recibido": recibido, "saldo": saldo, "tarea_id": None})

    servicios = db.query(Pago, Tarea).join(Tarea, Tarea.id == Pago.tarea_id).all() if not mensual else []
    for pago, tarea in servicios:
        fecha = tarea.fecha_vencimiento or _fecha_local(tarea.fecha_asignacion)
        if fecha is None:
            continue
        if inicio <= fecha <= fin and tarea.estado != "cancelada":
            previsto_tareas += pago.monto
        recibido = recibidos_pagos.get(pago.id, CERO)
        saldo = max(pago.monto - recibido, CERO)
        if not saldo:
            continue
        confirmado = pago.estado == "pagado" and (pago.fecha_pago is None or _fecha_local(pago.fecha_pago) <= corte)
        if confirmado:
            cliente = por_id.get(tarea.cliente_id)
            por_conciliar.append({**(_ficha(cliente) if cliente else {"cliente_id": None, "cliente_nombre": "Sin cliente registrado", "documento": None}),
                "pago_id": pago.id, "tarea_id": tarea.id, "titulo": tarea.titulo, "importe": saldo})
        elif fecha <= corte and tarea.estado != "cancelada":
            agregar(tarea.cliente_id, "tareas", {"anio": fecha.year, "mes": fecha.month,
                "titulo": tarea.titulo, "monto": pago.monto, "recibido": recibido,
                "saldo": saldo, "tarea_id": tarea.id})

    # Recepción real del dinero, aunque pague períodos anteriores o anticipados.
    recibos = db.query(Movimiento, Cliente.nombre_cliente, Cliente.ruc_cedula,
        CuentaDinero.nombre, CargoMensual.anio, CargoMensual.mes, Tarea.titulo
    ).select_from(Movimiento).outerjoin(Cliente, Cliente.id == Movimiento.cliente_id).join(CuentaDinero, CuentaDinero.id == Movimiento.cuenta_id
    ).outerjoin(ReciboMensual, ReciboMensual.movimiento_id == Movimiento.id
    ).outerjoin(CargoMensual, CargoMensual.id == ReciboMensual.cargo_id
    ).outerjoin(Pago, Pago.id == Movimiento.pago_id).outerjoin(Tarea, Tarea.id == Pago.tarea_id).filter(
        Movimiento.anulado.is_(False), Movimiento.tipo == "ingreso", Movimiento.concepto == "cobro",
        Movimiento.fecha >= inicio, Movimiento.fecha <= min(fin, date.today()),
        ReciboMensual.id.is_not(None) if mensual else (ReciboMensual.id.is_(None) & Pago.id.is_not(None)),
    )
    totales = recibos.with_entities(CargoMensual.id.is_not(None), func.sum(Movimiento.monto)).group_by(CargoMensual.id.is_not(None)).all()
    cobrado = {"honorarios": CERO, "tareas": CERO}
    for mensual, monto in totales:
        cobrado["honorarios" if mensual else "tareas"] = monto
    cobrado["total"] = cobrado["honorarios"] + cobrado["tareas"]
    pendientes = {tipo: sum((d[tipo] for d in deudores.values()), CERO) for tipo in ("honorarios", "tareas", "total")}
    texto = buscar.strip().casefold()

    def coincide(fila):
        return not texto or texto in fila["cliente_nombre"].casefold() or texto in (fila.get("documento") or "")

    if texto:
        patron = "%" + buscar.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        recibos = recibos.filter(or_(Cliente.nombre_cliente.ilike(patron, escape="\\"),
            Cliente.ruc_cedula.ilike(patron, escape="\\"),
            (Movimiento.cliente_id.is_(None) if texto in "sin cliente registrado" else False)))
    total_recibos = recibos.count()
    paginas = max(1, (total_recibos + 49) // 50)
    pagina = min(pagina, paginas)
    pagos = []
    for movimiento, nombre, documento, cuenta, cargo_anio, cargo_mes, titulo in recibos.order_by(
        Movimiento.fecha.desc(), Movimiento.id.desc()).offset((pagina - 1) * 50).limit(50).all():
        pagos.append({"movimiento_id": movimiento.id, "fecha": movimiento.fecha, "cliente_id": movimiento.cliente_id,
            "cliente_nombre": nombre or "Sin cliente registrado", "documento": documento,
            "tipo": "honorarios" if cargo_anio is not None else "tareas", "anio": cargo_anio, "mes": cargo_mes,
            "tarea_id": movimiento.tarea_id, "titulo": f"Honorarios {cargo_mes:02}/{cargo_anio}" if cargo_anio is not None else titulo,
            "monto": movimiento.monto, "cuenta": cuenta})
    return {"anio": anio, "mes": mes, "fecha_corte": corte, "origen": origen,
        "clientes_activos": sum(c.activo for c in clientes),
        "previsto": {"honorarios": previsto_honorarios, "tareas": previsto_tareas, "total": previsto_honorarios + previsto_tareas},
        "cobrado": cobrado, "pendiente": pendientes,
        "por_preparar": por_preparar, "importe_por_preparar": sum((c["monto"] for c in por_preparar), CERO),
        "por_configurar": [c for c in por_configurar if coincide(c)], "por_configurar_total": len(por_configurar),
        "por_conciliar": [p for p in por_conciliar if coincide(p)], "por_conciliar_total": len(por_conciliar),
        "deudores": sorted((d for d in deudores.values() if coincide(d)), key=lambda d: (-d["total"], d["cliente_nombre"])),
        "pagos": pagos, "pagos_total": total_recibos, "pagina": pagina, "paginas": paginas}


def preparar_mensualidades(db, usuario, anio, mes, esperados):
    _gerente(usuario)
    inicio, _, _ = _fechas(anio, mes)
    # Mismo orden que los bloqueos individuales, una transacción para todo el lote.
    clientes = db.query(Cliente).filter(Cliente.activo.is_(True)).order_by(Cliente.id).with_for_update().populate_existing().all()
    cargos = db.query(CargoMensual).filter_by(anio=anio, mes=mes).all()
    candidatos, _ = _candidatos(clientes, cargos, inicio)
    valores = {c["cliente_id"]: c["monto"] for c in candidatos}
    if len(esperados) != len({e.cliente_id for e in esperados}) or valores != {e.cliente_id: e.monto for e in esperados}:
        raise HTTPException(409, "Los honorarios o las mensualidades cambiaron; actualiza el resumen")
    nuevos = [CargoMensual(cliente_id=cliente_id, anio=anio, mes=mes, monto=monto) for cliente_id, monto in valores.items()]
    try:
        db.add_all(nuevos)
        db.flush()
        for cargo in nuevos:
            db.add(Auditoria(usuario_id=usuario.id, accion="definir", tabla_afectada="cargos_mensuales",
                registro_id=cargo.id, detalle=f"Preparación de honorarios {mes:02}/{anio}, cliente {cargo.cliente_id}: {cargo.monto}"))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Las mensualidades cambiaron; actualiza el resumen") from None
    except Exception:
        db.rollback()
        raise
    return {"creados": len(valores)}
