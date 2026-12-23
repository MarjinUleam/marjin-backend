"""Autores reales de preparación, consultados por lote sin permisos manuales."""
from sqlalchemy import and_, literal, or_, select, union

from app.models.avance import AvanceMensual, HistorialAvance
from app.models.calendario_vencimiento import CalendarioVencimientoSRI as Vencimiento
from app.models.comentario_tarea import ComentarioTarea
from app.models.documento_adjunto import DocumentoAdjunto
from app.models.historial_tarea import HistorialTarea
from app.models.tarea import Tarea
from app.models.usuario import Usuario


def _meses_de_la_declaracion():
    return and_(
        AvanceMensual.cliente_id == Tarea.cliente_id,
        AvanceMensual.anio == Vencimiento.periodo_anio,
        or_(
            and_(Vencimiento.tipo_declaracion == "iva_mensual", AvanceMensual.mes == Vencimiento.periodo_mes),
            and_(Vencimiento.tipo_declaracion == "iva_semestral", Vencimiento.periodo_mes == 6, AvanceMensual.mes <= 6),
            and_(Vencimiento.tipo_declaracion == "iva_semestral", Vencimiento.periodo_mes == 12, AvanceMensual.mes >= 7),
        ),
    )


def cargar_aportantes_tareas(db, tareas):
    ids = [t.id for t in tareas]
    por_tarea = {id_: {} for id_ in ids}
    directos = {id_: {} for id_ in ids}
    if ids:
        # Crear/asignar una tarea o elegir colaboradores no es prepararla.
        fuentes = union(
            select(HistorialTarea.tarea_id, HistorialTarea.usuario_id, literal(True).label("directo")).where(
                HistorialTarea.tarea_id.in_(ids),
                HistorialTarea.accion.in_(("estado", "checklist", "requisitos_listos", "declarada", "editada", "documento", "comentario")),
            ),
            select(ComentarioTarea.tarea_id, ComentarioTarea.usuario_id, literal(True)).where(ComentarioTarea.tarea_id.in_(ids)),
            select(DocumentoAdjunto.tarea_id, DocumentoAdjunto.usuario_id, literal(True)).where(DocumentoAdjunto.tarea_id.in_(ids)),
            select(Tarea.id.label("tarea_id"), HistorialAvance.usuario_id, literal(False)).join(
                Vencimiento, Vencimiento.id == Tarea.calendario_vencimiento_id
            ).join(AvanceMensual, _meses_de_la_declaracion()).join(
                HistorialAvance, HistorialAvance.avance_id == AvanceMensual.id
            ).where(Tarea.id.in_(ids), Tarea.tipo == "declaracion", HistorialAvance.accion == "paso"),
        ).subquery()
        filas = db.query(fuentes.c.tarea_id, Usuario.id, Usuario.nombre, fuentes.c.directo).join(
            Usuario, Usuario.id == fuentes.c.usuario_id
        ).order_by(Usuario.nombre, Usuario.id).all()
        for tarea_id, usuario_id, nombre, directo in filas:
            por_tarea[tarea_id][usuario_id] = {"id": usuario_id, "nombre": nombre}
            if directo:
                directos[tarea_id][usuario_id] = por_tarea[tarea_id][usuario_id]
        if any(t.tipo == "declaracion" and t.calendario_vencimiento_id for t in tareas):
            actuales = db.query(Tarea.id, AvanceMensual.pasos).join(
                Vencimiento, Vencimiento.id == Tarea.calendario_vencimiento_id
            ).join(AvanceMensual, _meses_de_la_declaracion()).filter(
                Tarea.id.in_(ids), Tarea.tipo == "declaracion"
            ).all()
            for tarea_id, pasos in actuales:
                for paso in (pasos or {}).values():
                    if paso.get("usuario_id") and paso.get("usuario_nombre"):
                        por_tarea[tarea_id].setdefault(paso["usuario_id"],
                            {"id": paso["usuario_id"], "nombre": paso["usuario_nombre"]})
    for tarea in tareas:
        tarea._aportantes = sorted(por_tarea[tarea.id].values(), key=lambda p: (p["nombre"].casefold(), p["id"]))
        tarea._aportantes_directos = list(directos[tarea.id].values())
    return tareas


def aportantes_avances(db, registros, tareas):
    por_cliente = {}
    for registro in registros:
        autores = por_cliente.setdefault(registro.cliente_id, {})
        for paso in (registro.pasos or {}).values():
            if paso.get("usuario_id") and paso.get("usuario_nombre"):
                autores[paso["usuario_id"]] = {"id": paso["usuario_id"], "nombre": paso["usuario_nombre"]}
    ids = [r.id for r in registros]
    if ids:
        clientes = {r.id: r.cliente_id for r in registros}
        filas = db.query(HistorialAvance.avance_id, Usuario.id, Usuario.nombre).join(
            Usuario, Usuario.id == HistorialAvance.usuario_id
        ).filter(HistorialAvance.avance_id.in_(ids), HistorialAvance.accion == "paso").distinct().all()
        for avance_id, usuario_id, nombre in filas:
            por_cliente.setdefault(clientes[avance_id], {})[usuario_id] = {"id": usuario_id, "nombre": nombre}
    for tarea in tareas:
        autores = por_cliente.setdefault(tarea.cliente_id, {})
        # Los avances de otro mes del mismo semestre no son aportes a este
        # mes. Sus documentos/comentarios sí pertenecen a la declaración común.
        for persona in getattr(tarea, "_aportantes_directos", []):
            autores[persona["id"]] = persona
    return {cliente_id: sorted(personas.values(), key=lambda p: (p["nombre"].casefold(), p["id"]))
            for cliente_id, personas in por_cliente.items()}
