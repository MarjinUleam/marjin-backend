"""Prioridades de declaraciones registradas, agrupadas por cliente."""
from calendar import monthrange
from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import or_

from app.models.calendario_vencimiento import CalendarioVencimientoSRI as Vencimiento
from app.models.cliente import Cliente
from app.models.configuracion_sistema import ConfiguracionSistema
from app.models.tarea import Tarea
from app.services.configuracion_service import DIAS_AVISO_POR_DEFECTO


def mapa_clientes(db, usuario, dias=30, cliente_id=None, *, hoy=None):
    if usuario.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no tiene acceso a las declaraciones")
    if not 1 <= dias <= 90:
        raise HTTPException(422, "Elige entre 1 y 90 días")
    hoy = hoy or date.today()
    aviso = db.query(ConfiguracionSistema.dias_aviso_vencimiento).filter_by(id=1).scalar()
    aviso = aviso if aviso is not None else DIAS_AVISO_POR_DEFECTO
    ventana = max(dias, aviso)
    hasta = hoy + timedelta(days=ventana)
    # El día acordado puede estar al comienzo del mes de vencimiento.
    fin_mes = hasta.replace(day=monthrange(hasta.year, hasta.month)[1])
    tareas = db.query(Tarea.id).filter(Tarea.calendario_vencimiento_id == Vencimiento.id)
    terminada = tareas.filter(or_(Tarea.declarado_en.isnot(None), Tarea.estado == "completada")).exists()
    pendiente = tareas.filter(Tarea.declarado_en.is_(None), Tarea.estado.notin_(["completada", "cancelada"])).exists()
    filas = db.query(
        Vencimiento.id.label("vencimiento_id"), Vencimiento.cliente_id,
        Cliente.nombre_cliente, Cliente.ruc_cedula, Cliente.dia_atencion,
        Vencimiento.fecha_vencimiento, Vencimiento.tipo_declaracion,
        Vencimiento.periodo_anio, Vencimiento.periodo_mes,
    ).join(Cliente, Cliente.id == Vencimiento.cliente_id).filter(
        Cliente.activo.is_(True), ~terminada,
        or_(~tareas.exists(), pendiente),
        # Una fecha histórica generada sin trabajo registrado no demuestra
        # que el cliente siga debiendo esa declaración.
        or_(Vencimiento.fecha_vencimiento >= hoy, pendiente),
        Vencimiento.fecha_vencimiento <= fin_mes,
        or_(Cliente.regimen_tributario.is_(None), Cliente.regimen_tributario != "por_confirmar", pendiente),
    )
    if cliente_id is not None:
        filas = filas.filter(Vencimiento.cliente_id == cliente_id)
    por_cliente = {}
    for fila in filas.all():
        fecha = fila.fecha_vencimiento
        atencion = min(fecha, fecha.replace(day=fila.dia_atencion)) if fila.dia_atencion else fecha
        if atencion > hasta:
            continue
        dias_restantes = (atencion - hoy).days
        nivel = "vencido" if fecha < hoy else "urgente" if dias_restantes <= min(2, aviso) else "proximo" if dias_restantes <= aviso else "programado"
        dato = dict(cliente_id=fila.cliente_id, cliente_nombre=fila.nombre_cliente,
                    documento=fila.ruc_cedula, vencimiento_id=fila.vencimiento_id,
                    tipo_declaracion=fila.tipo_declaracion, periodo_anio=fila.periodo_anio,
                    periodo_mes=fila.periodo_mes, fecha_atencion=atencion,
                    fecha_vencimiento=fecha, dias_restantes=dias_restantes, nivel=nivel,
                    declaraciones_pendientes=1)
        anterior = por_cliente.get(fila.cliente_id)
        if anterior:
            cantidad = anterior["declaraciones_pendientes"] + 1
            if (atencion, fecha, fila.vencimiento_id) < (anterior["fecha_atencion"], anterior["fecha_vencimiento"], anterior["vencimiento_id"]):
                por_cliente[fila.cliente_id] = dato
            por_cliente[fila.cliente_id]["declaraciones_pendientes"] = cantidad
        else:
            por_cliente[fila.cliente_id] = dato
    niveles = {"vencido": 0, "urgente": 1, "proximo": 2, "programado": 3}
    clientes = sorted(por_cliente.values(), key=lambda c: (niveles[c["nivel"]], c["fecha_atencion"], c["cliente_nombre"].casefold(), c["cliente_id"]))
    resumen = {nivel: sum(c["nivel"] == nivel for c in clientes) for nivel in niveles}
    return dict(hoy=hoy, hasta=hasta, ventana_dias=ventana, dias_aviso=aviso, resumen=resumen, clientes=clientes)
