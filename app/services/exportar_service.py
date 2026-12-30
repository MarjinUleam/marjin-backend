from datetime import date

from sqlalchemy.orm import Session

from app.core.csv_export import generar_csv
from app.core.fechas import validar_rango
from app.models.usuario import Usuario
from app.services import cliente_service, pago_service, tarea_service


def exportar_clientes_csv(db: Session, usuario_actual: Usuario) -> str:
    """Mismas reglas de visibilidad que GET /clientes: gerente ve todos, trabajador solo los suyos."""
    clientes = cliente_service.listar_clientes_visibles(db, usuario_actual)
    columnas = [
        ("Cliente", lambda c: c.nombre_cliente),
        ("RUC/Cédula", lambda c: c.ruc_cedula),
        ("Tipo de contribuyente", lambda c: c.tipo_contribuyente),
        ("Régimen tributario", lambda c: c.regimen_tributario),
        ("Responsable", lambda c: c.responsable_nombre),
        ("Teléfono", lambda c: c.telefono),
        ("Email", lambda c: c.email),
        ("Activo", lambda c: "Sí" if c.activo else "No"),
        ("Fecha de registro", lambda c: c.fecha_registro),
    ]
    return generar_csv(clientes, columnas)


def exportar_tareas_csv(db: Session, usuario_actual: Usuario) -> str:
    """Mismas reglas de visibilidad que GET /tareas: gerente ve todas, trabajador solo las suyas."""
    tareas = tarea_service.listar_tareas_visibles(db, usuario_actual, estado=None)
    columnas = [
        ("Tarea", lambda t: t.titulo),
        ("Cliente", lambda t: t.cliente_nombre),
        ("Asignado a", lambda t: t.usuario_asignado_nombre),
        ("Estado", lambda t: t.estado),
        ("Fecha de vencimiento", lambda t: t.fecha_vencimiento),
        ("Fecha de asignación", lambda t: t.fecha_asignacion),
        ("Fecha de completado", lambda t: t.fecha_completado),
    ]
    return generar_csv(tareas, columnas)


def exportar_pagos_csv(
    db: Session,
    usuario_actual: Usuario,
    fecha_desde: date | None = None,
    fecha_hasta: date | None = None,
) -> str:
    """Mismas reglas de visibilidad que GET /pagos: gerente ve todos, trabajador solo los de sus tareas."""
    validar_rango(fecha_desde, fecha_hasta)
    pagos = pago_service.listar_pagos_visibles(db, usuario_actual, estado=None, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta)
    columnas = [
        ("ID", lambda p: p.id),
        ("Tarea", lambda p: p.tarea_titulo),
        ("Cliente", lambda p: p.cliente_nombre),
        ("Asignado a", lambda p: p.usuario_asignado_nombre),
        ("Monto", lambda p: p.monto),
        ("Estado", lambda p: p.estado),
        ("Fecha de pago", lambda p: p.fecha_pago),
    ]
    return generar_csv(pagos, columnas)
