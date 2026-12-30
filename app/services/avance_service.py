from copy import deepcopy
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload, selectinload

from app.models.avance import AvanceColaborador, AvanceMensual, HistorialAvance
from app.models.calendario_vencimiento import CalendarioVencimientoSRI
from app.models.cliente import Cliente
from app.models.historial_tarea import HistorialTarea
from app.models.notificacion import Notificacion
from app.models.tarea import Tarea
from app.models.usuario import Usuario
from app.schemas.avance import AvanceRespuesta, ColaboradoresActualizar, PasoActualizar, PasoRespuesta
from app.services.aportantes_service import aportantes_avances, cargar_aportantes_tareas

PASOS = {
    "facturas": "Facturas descargadas", "compras": "Compras subidas",
    "ventas": "Ventas registradas", "retenciones": "Retenciones",
    "conciliacion": "Conciliación", "contabilidad": "Transferencia a contabilidad",
}
PRINCIPALES = ("facturas", "compras", "ventas", "retenciones")
RESUELTOS = {"completado", "sin_documentos", "no_aplica"}
NOTAS_LEGACY = {
    "paso_facturas_descargadas": "Facturas", "paso_compras_subidas": "Compras",
    "paso_ventas_registradas": "Ventas", "paso_retenciones": "Retenciones",
}


def validar_periodo(anio, mes):
    if not 2000 <= anio <= 2100 or not 1 <= mes <= 12:
        raise HTTPException(422, "Selecciona un mes válido y un año entre 2000 y 2100")


def _rol(usuario):
    if usuario.rol.codigo not in ("gerente", "trabajador"):
        raise HTTPException(403, "Tu rol no tiene acceso al control de avances")
    return usuario.rol.codigo


def _registro(db, cliente_id, anio, mes):
    return db.query(AvanceMensual).options(
        selectinload(AvanceMensual.colaboradores).joinedload(AvanceColaborador.usuario),
        joinedload(AvanceMensual.revision_enviada_por), joinedload(AvanceMensual.revision_revisada_por)
    ).filter_by(cliente_id=cliente_id, anio=anio, mes=mes).first()


def _cliente_autorizado(db, usuario, cliente_id, anio, mes, bloquear=False):
    validar_periodo(anio, mes)
    _rol(usuario)
    query = db.query(Cliente).options(joinedload(Cliente.responsable)).filter_by(id=cliente_id)
    # Serializa escrituras y envíos a revisión del mismo cliente en PostgreSQL.
    # Los GET permanecen libres de bloqueos de escritura.
    if bloquear:
        query = query.with_for_update(of=Cliente)
    cliente = query.first()
    if cliente is None:
        raise HTTPException(404, "Cliente no encontrado")
    registro = _registro(db, cliente_id, anio, mes)
    return cliente, registro


def pasos_del_mes(registro):
    guardados = registro.pasos if registro else {}
    return {
        paso: guardados.get(paso, {"estado": "pendiente" if paso in PRINCIPALES else "no_aplica", "observacion": ""})
        for paso in PASOS
    }


def resumen_pasos(pasos):
    activos = [p for clave, p in pasos.items() if clave in PRINCIPALES or p["estado"] != "no_aplica"]
    completados = sum(p["estado"] in RESUELTOS for p in activos)
    if any(p["estado"] == "bloqueado" for p in activos):
        estado = "bloqueado"
    elif completados == len(activos):
        estado = "listo"
    elif any(p["estado"] != "pendiente" for p in activos):
        estado = "en_proceso"
    else:
        estado = "pendiente"
    return estado, completados, len(activos)


def _tareas_periodo(db, cliente_ids, anio, mes):
    if not cliente_ids:
        return []
    tareas = db.query(Tarea).join(CalendarioVencimientoSRI).options(joinedload(Tarea.calendario_vencimiento)).filter(
        Tarea.cliente_id.in_(cliente_ids), Tarea.tipo == "declaracion", Tarea.estado != "cancelada",
        CalendarioVencimientoSRI.periodo_anio == anio,
        or_(
            and_(CalendarioVencimientoSRI.tipo_declaracion == "iva_mensual", CalendarioVencimientoSRI.periodo_mes == mes),
            and_(CalendarioVencimientoSRI.tipo_declaracion == "iva_semestral", CalendarioVencimientoSRI.periodo_mes == (6 if mes <= 6 else 12)),
        ),
    ).order_by(Tarea.id).all()
    return cargar_aportantes_tareas(db, tareas)


def _notas_anteriores(db, cliente_ids, usuario):
    if not cliente_ids:
        return []
    query = db.query(Tarea).filter(Tarea.cliente_id.in_(cliente_ids), Tarea.tipo == "declaracion").filter(
        or_(*(getattr(Tarea, campo).isnot(None) for campo in NOTAS_LEGACY))
    )
    return query.order_by(Tarea.id.desc()).all()


def _estado_revision(registro):
    if registro and registro.revision_revisada_en:
        return "revisado"
    if registro and registro.revision_enviada_en:
        return "en_revision"
    return "sin_enviar"


def _respuesta(cliente, registro, usuario, anio, mes, tareas=(), anteriores=(), aportantes=()):
    pasos = pasos_del_mes(registro)
    estado, completados, total = resumen_pasos(pasos)
    grupo = "empresas" if cliente.tipo_contribuyente == "sociedad" else "mensual"
    if cliente.frecuencia_iva == "semestral":
        grupo = "semestral"
    elif cliente.frecuencia_iva in ("no_aplica", "pendiente") or len(cliente.ruc_cedula.strip()) != 13:
        grupo = "otros"
    return AvanceRespuesta(
        cliente_id=cliente.id, cliente_nombre=cliente.nombre_cliente, ruc=cliente.ruc_cedula,
        sistema_facturacion=cliente.sistema_facturacion, grupo=grupo, anio=anio, mes=mes,
        version=registro.version if registro else 0,
        responsable={"id": cliente.usuario_responsable_id, "nombre": cliente.responsable_nombre},
        colaboradores=[{"id": c.usuario_id, "nombre": c.usuario.nombre} for c in (registro.colaboradores if registro else [])],
        aportantes=list(aportantes),
        pasos=pasos, estado=estado, completados=completados, total_pasos=total,
        actualizado_en=registro.actualizado_en if registro else None,
        revision_estado=_estado_revision(registro),
        revision_enviada_en=registro.revision_enviada_en if registro else None,
        revision_enviada_por={"id": registro.revision_enviada_por.id, "nombre": registro.revision_enviada_por.nombre} if registro and registro.revision_enviada_por else None,
        revision_revisada_en=registro.revision_revisada_en if registro else None,
        revision_revisada_por={"id": registro.revision_revisada_por.id, "nombre": registro.revision_revisada_por.nombre} if registro and registro.revision_revisada_por else None,
        puede_vincular=len(cliente.ruc_cedula.strip()) == 13 and cliente.frecuencia_iva in ("mensual", "semestral"),
        editable=cliente.activo and not any(t.declarado for t in tareas),
        declaraciones=[{
            "id": t.id, "titulo": t.titulo, "estado": t.estado, "declarado": t.declarado,
            "puede_abrir": True,
            "fecha_vencimiento": t.fecha_vencimiento.isoformat() if t.fecha_vencimiento else None,
            "periodo": f"{anio}-{t.calendario_vencimiento.periodo_mes:02d}",
        } for t in tareas],
        notas_anteriores=[{
            "tarea_id": t.id, "titulo": t.titulo,
            "notas": {etiqueta: getattr(t, campo) for campo, etiqueta in NOTAS_LEGACY.items() if getattr(t, campo)},
        } for t in anteriores],
    )


def listar(db, usuario, anio, mes):
    validar_periodo(anio, mes)
    _rol(usuario)
    query = db.query(Cliente).options(joinedload(Cliente.responsable)).filter(Cliente.activo.is_(True))
    clientes = query.order_by(Cliente.nombre_cliente, Cliente.id).all()
    ids = [c.id for c in clientes]
    if not ids:
        return []
    registros = db.query(AvanceMensual).options(
        selectinload(AvanceMensual.colaboradores).joinedload(AvanceColaborador.usuario),
        joinedload(AvanceMensual.revision_enviada_por), joinedload(AvanceMensual.revision_revisada_por)
    ).filter(AvanceMensual.cliente_id.in_(ids), AvanceMensual.anio == anio, AvanceMensual.mes == mes).all()
    por_cliente = {r.cliente_id: r for r in registros}
    tareas, anteriores = {}, {}
    tareas_periodo = _tareas_periodo(db, ids, anio, mes)
    aportantes = aportantes_avances(db, registros, tareas_periodo)
    for t in tareas_periodo:
        tareas.setdefault(t.cliente_id, []).append(t)
    for t in _notas_anteriores(db, ids, usuario):
        anteriores.setdefault(t.cliente_id, []).append(t)
    return [_respuesta(c, por_cliente.get(c.id), usuario, anio, mes, tareas.get(c.id, ()), anteriores.get(c.id, ()), aportantes.get(c.id, ())) for c in clientes]


def obtener(db, usuario, cliente_id, anio, mes):
    cliente, registro = _cliente_autorizado(db, usuario, cliente_id, anio, mes)
    tareas = _tareas_periodo(db, [cliente_id], anio, mes)
    aportantes = aportantes_avances(db, [registro] if registro else [], tareas)
    return _respuesta(cliente, registro, usuario, anio, mes,
        tareas, _notas_anteriores(db, [cliente_id], usuario), aportantes.get(cliente_id, ()))


def _conflicto():
    raise HTTPException(409, "Otra persona actualizó este mes. Recarga los avances y vuelve a guardar.")


def _reservar_version(db, cliente, registro, anio, mes, version):
    if not cliente.activo:
        raise HTTPException(400, "No se pueden modificar avances de un cliente inactivo")
    if registro is None:
        if version != 0:
            _conflicto()
        registro = AvanceMensual(cliente_id=cliente.id, anio=anio, mes=mes, pasos={}, version=1)
        db.add(registro)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            _conflicto()
    else:
        # UPDATE condicional: dos pantallas con la misma versión no pueden pisarse.
        filas = db.query(AvanceMensual).filter_by(id=registro.id, version=version).update(
            {AvanceMensual.version: version + 1}, synchronize_session=False
        )
        if filas != 1:
            db.rollback()
            _conflicto()
        db.refresh(registro)
    return registro


def actualizar(db, usuario, cliente_id, anio, mes, datos: PasoActualizar):
    cliente, registro = _cliente_autorizado(db, usuario, cliente_id, anio, mes, bloquear=True)
    tareas = _tareas_periodo(db, [cliente_id], anio, mes)
    if any(t.declarado for t in tareas):
        raise HTTPException(409, "Este período ya fue declarado. El gerente debe reabrir la declaración para corregirlo.")
    version_actual = registro.version if registro else 0
    if datos.anterior is not None:
        actual = PasoRespuesta.model_validate(pasos_del_mes(registro)[datos.paso]).model_dump(mode="json")
        if actual != datos.anterior.model_dump(mode="json"):
            _conflicto()
        # El paso sigue intacto: se pueden combinar cambios en otros pasos.
        datos.version = version_actual
    registro = _reservar_version(db, cliente, registro, anio, mes, datos.version)
    anterior = deepcopy(pasos_del_mes(registro)[datos.paso])
    ahora = datetime.now(timezone.utc)
    nuevo = {"estado": datos.estado, "observacion": datos.observacion, "usuario_id": usuario.id,
             "usuario_nombre": usuario.nombre, "actualizado_en": ahora.isoformat()}
    registro.pasos = {**(registro.pasos or {}), datos.paso: nuevo}
    registro.actualizado_en = ahora
    estado_revision = _estado_revision(registro)
    if estado_revision != "sin_enviar":
        registro.revision_enviada_en = registro.revision_enviada_por_id = None
        registro.revision_revisada_en = registro.revision_revisada_por_id = None
        db.add(HistorialAvance(avance_id=registro.id, usuario_id=usuario.id, accion="revision_reabierta",
            anterior={"revision_estado": estado_revision}, nuevo={"revision_estado": "sin_enviar"},
            detalle="Revisión del mes reabierta al modificar un paso u observación"))
    db.add(HistorialAvance(
        avance_id=registro.id, usuario_id=usuario.id, accion="paso", paso=datos.paso,
        anterior=anterior, nuevo=nuevo, detalle=f"{PASOS[datos.paso]}: {anterior['estado']} → {datos.estado}",
    ))
    if resumen_pasos(pasos_del_mes(registro))[0] != "listo":
        for tarea in tareas:
            if tarea.estado == "requisitos_listos":
                tarea.estado = "en_proceso"
                tarea.requisitos_completos_en = None
                tarea.requisitos_completos_por_id = None
                db.add(HistorialTarea(tarea_id=tarea.id, usuario_id=usuario.id, accion="estado",
                    detalle=f"Preparación reabierta al actualizar los avances de {mes:02d}/{anio}"))
    db.commit()
    return obtener(db, usuario, cliente_id, anio, mes)


def colaboradores(db, usuario, cliente_id, anio, mes, datos: ColaboradoresActualizar):
    cliente, registro = _cliente_autorizado(db, usuario, cliente_id, anio, mes, bloquear=True)
    if _rol(usuario) != "gerente" and cliente.usuario_responsable_id != usuario.id:
        raise HTTPException(403, "Solo el gerente o la responsable del cliente pueden autorizar colaboradores")
    ids = set(datos.usuario_ids) - {cliente.usuario_responsable_id}
    personas = db.query(Usuario).options(joinedload(Usuario.rol)).filter(Usuario.id.in_(ids)).all() if ids else []
    if len(personas) != len(ids) or any(not p.activo or p.rol.codigo != "trabajador" for p in personas):
        raise HTTPException(422, "Los colaboradores deben ser trabajadores activos")
    registro = _reservar_version(db, cliente, registro, anio, mes, datos.version)
    antes = [c.usuario_id for c in registro.colaboradores]
    # Mantener las asociaciones existentes evita borrar/reinsertar una misma PK.
    registro.colaboradores = [c for c in registro.colaboradores if c.usuario_id in ids]
    existentes = {c.usuario_id for c in registro.colaboradores}
    registro.colaboradores.extend(AvanceColaborador(usuario_id=p.id) for p in personas if p.id not in existentes)
    registro.actualizado_en = datetime.now(timezone.utc)
    db.add(HistorialAvance(avance_id=registro.id, usuario_id=usuario.id, accion="colaboradores",
        anterior={"usuario_ids": antes}, nuevo={"usuario_ids": sorted(ids)},
        detalle="Colaboradores del mes: " + (", ".join(p.nombre for p in personas) or "sin colaboradores adicionales")))
    db.commit()
    return obtener(db, usuario, cliente_id, anio, mes)


def historial(db, usuario, cliente_id, anio, mes):
    _, registro = _cliente_autorizado(db, usuario, cliente_id, anio, mes)
    if not registro:
        return []
    return db.query(HistorialAvance).options(joinedload(HistorialAvance.usuario)).filter_by(avance_id=registro.id).order_by(
        HistorialAvance.fecha.desc(), HistorialAvance.id.desc()
    ).limit(200).all()


def obtener_referencia(db, usuario, avance_id):
    registro = db.get(AvanceMensual, avance_id)
    if registro is None:
        raise HTTPException(404, "Avance no encontrado")
    return obtener(db, usuario, registro.cliente_id, registro.anio, registro.mes)


def revisar_mes(db, usuario, cliente_id, anio, mes, version, aprobar=False):
    """Envía/revisa únicamente el mes; no modifica tareas ni declaraciones."""
    if aprobar and _rol(usuario) != "gerente":
        raise HTTPException(403, "Solo la gerente puede marcar un mes como revisado")
    cliente, registro = _cliente_autorizado(db, usuario, cliente_id, anio, mes, bloquear=True)
    if not cliente.activo:
        raise HTTPException(400, "El cliente está inactivo")
    if any(t.declarado for t in _tareas_periodo(db, [cliente_id], anio, mes)):
        raise HTTPException(409, "La declaración ya fue presentada. La gerente debe reabrirla antes de revisar cambios")
    if resumen_pasos(pasos_del_mes(registro))[0] != "listo":
        raise HTTPException(400, f"Completa los pasos de {mes:02d}/{anio} antes de enviar este mes a revisión")
    anterior = _estado_revision(registro)
    if anterior == "revisado" or (not aprobar and anterior == "en_revision"):
        return obtener(db, usuario, cliente_id, anio, mes)
    if aprobar and anterior != "en_revision":
        raise HTTPException(400, "Primero envía este mes a revisión")
    registro = _reservar_version(db, cliente, registro, anio, mes, version)
    ahora = datetime.now(timezone.utc)
    if aprobar:
        registro.revision_revisada_en = ahora
        registro.revision_revisada_por_id = usuario.id
        aportantes = aportantes_avances(db, [registro], _tareas_periodo(db, [cliente_id], anio, mes))
        destinatarios = {cliente.usuario_responsable_id} | {p["id"] for p in aportantes.get(cliente_id, [])}
        mensaje = f'{usuario.nombre} revisó los avances de {cliente.nombre_cliente} de {mes:02d}/{anio}'
        accion = "mes_revisado"
    else:
        registro.revision_enviada_en = ahora
        registro.revision_enviada_por_id = usuario.id
        destinatarios = {u.id for u in db.query(Usuario).filter(Usuario.activo.is_(True), Usuario.rol.has(codigo="gerente")).all()}
        mensaje = f'{usuario.nombre} envió a revisión los avances de {cliente.nombre_cliente} de {mes:02d}/{anio}'
        accion = "revision_mes"
    registro.actualizado_en = ahora
    db.add(HistorialAvance(avance_id=registro.id, usuario_id=usuario.id, accion=accion,
        anterior={"revision_estado": anterior}, nuevo={"revision_estado": "revisado" if aprobar else "en_revision"},
        detalle=f'{"Mes revisado" if aprobar else "Mes enviado a revisión"}: {mes:02d}/{anio}'))
    destinos = destinatarios - {usuario.id}
    activos = db.query(Usuario.id).filter(Usuario.id.in_(destinos), Usuario.activo.is_(True),
        or_(Usuario.rol.has(codigo="gerente"), Usuario.rol.has(codigo="trabajador"))).all() if destinos else []
    for (destino,) in activos:
        db.add(Notificacion(usuario_destino_id=destino, tipo=accion, referencia_id=registro.id,
            referencia_tipo="avance", mensaje=mensaje[:300]))
    db.commit()
    return obtener(db, usuario, cliente_id, anio, mes)



def _vincular_declaracion(db, usuario, cliente, anio, mes):
    from app.services import calendario_service, tarea_service
    frecuencia = cliente.frecuencia_iva
    if frecuencia not in ("mensual", "semestral") or not cliente.ruc_cedula.strip().isdigit() or len(cliente.ruc_cedula.strip()) != 13:
        raise HTTPException(400, "Este cliente no tiene una obligación de IVA configurada")
    asignado = tarea_service.resolver_asignado_declaracion(db, cliente, usuario)
    tipo = "iva_mensual" if frecuencia == "mensual" else "iva_semestral"
    periodo_mes = mes if tipo == "iva_mensual" else (6 if mes <= 6 else 12)
    # Ya está bloqueada la fila del cliente: todas las creaciones del período
    # usan este mismo bloqueo para evitar tareas o vencimientos duplicados.
    calendario_service.generar_vencimientos_de_cliente(db, cliente, anio)
    db.flush()
    vencimiento = db.query(CalendarioVencimientoSRI).filter_by(
        cliente_id=cliente.id, tipo_declaracion=tipo, periodo_anio=anio, periodo_mes=periodo_mes,
    ).first()
    existente = db.query(Tarea).filter_by(calendario_vencimiento_id=vencimiento.id).first()
    if existente:
        raise HTTPException(409, "La tarea de este período está cancelada. El gerente debe revisarla antes de continuar")
    tarea = tarea_service._crear_tarea_de_vencimiento(db, vencimiento, cliente, asignado, usuario.id,
        "Vinculada automáticamente al enviar los avances a revisión", confirmar=False)
    return [tarea]


def enviar_revision(db, usuario, cliente_id, anio, mes):
    cliente, _ = _cliente_autorizado(db, usuario, cliente_id, anio, mes, bloquear=True)
    if not cliente.activo:
        raise HTTPException(400, "El cliente está inactivo")
    tareas = _tareas_periodo(db, [cliente_id], anio, mes)
    if not tareas:
        meses = list(range(1 if mes <= 6 else 7, 7 if mes <= 6 else 13)) if cliente.frecuencia_iva == "semestral" else [mes]
        faltan = [m for m in meses if resumen_pasos(pasos_del_mes(_registro(db, cliente_id, anio, m)))[0] != "listo"]
        if faltan:
            raise HTTPException(400, "Para enviar la declaración, completa estos meses: " + ", ".join(f"{m:02d}/{anio}" for m in faltan))
        tareas = _vincular_declaracion(db, usuario, cliente, anio, mes)
    for tarea in tareas:
        if tarea.declarado:
            raise HTTPException(409, "Este período ya fue declarado")
        vencimiento = tarea.calendario_vencimiento
        meses = [mes] if vencimiento.tipo_declaracion == "iva_mensual" else list(range(1 if mes <= 6 else 7, 7 if mes <= 6 else 13))
        registros = db.query(AvanceMensual).filter(AvanceMensual.cliente_id == cliente_id, AvanceMensual.anio == anio, AvanceMensual.mes.in_(meses)).all()
        por_mes = {r.mes: r for r in registros}
        faltan = [m for m in meses if resumen_pasos(pasos_del_mes(por_mes.get(m)))[0] != "listo"]
        if faltan:
            raise HTTPException(400, "Completa los avances de estos meses antes de enviar: " + ", ".join(f"{m:02d}/{anio}" for m in faltan))
    ahora = datetime.now(timezone.utc)
    gerentes = db.query(Usuario).filter(Usuario.activo.is_(True), Usuario.rol.has(codigo="gerente")).all()
    for tarea in tareas:
        if tarea.estado != "requisitos_listos":
            tarea.estado = "requisitos_listos"
            tarea.requisitos_completos_en = ahora
            tarea.requisitos_completos_por_id = usuario.id
            db.add(HistorialTarea(tarea_id=tarea.id, usuario_id=usuario.id, accion="requisitos_listos",
                detalle="Preparación mensual comprobada desde Control de avances"))
            for gerente in gerentes:
                db.add(Notificacion(usuario_destino_id=gerente.id, tipo="requisitos_listos",
                    referencia_id=tarea.id, referencia_tipo="tarea",
                    mensaje=f'{usuario.nombre} envió a revisión "{tarea.titulo}" ({cliente.nombre_cliente})'[:300]))
    db.commit()
    return obtener(db, usuario, cliente_id, anio, mes)
