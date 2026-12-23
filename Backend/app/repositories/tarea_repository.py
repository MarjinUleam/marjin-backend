from sqlalchemy import or_
from app.services.acceso_equipo import tarea_compartida
from sqlalchemy.orm import Session, joinedload

from app.models.tarea import Tarea
from app.services.aportantes_service import cargar_aportantes_tareas

# TareaRespuesta expone cliente_nombre/usuario_asignado_nombre/asignado_por_nombre
# (propiedades sobre estas 3 relaciones): sin precargarlas, cada fila listada
# dispara hasta 3 queries extra (N+1) además de la principal.
_RELACIONES_PARA_LISTADO = (
    joinedload(Tarea.cliente),
    joinedload(Tarea.usuario_asignado),
    joinedload(Tarea.asignado_por),
    joinedload(Tarea.calendario_vencimiento),
    joinedload(Tarea.categoria),
    joinedload(Tarea.cuenta),
    joinedload(Tarea.requisitos_completos_por),
    joinedload(Tarea.declarado_por),
)


def obtener_todas(db: Session, estado: str | None = None, cliente_id: int | None = None) -> list[Tarea]:
    query = db.query(Tarea).options(*_RELACIONES_PARA_LISTADO)
    if estado:
        query = query.filter(Tarea.estado == estado)
    if cliente_id is not None:
        query = query.filter(Tarea.cliente_id == cliente_id)
    return cargar_aportantes_tareas(db, query.order_by(Tarea.fecha_vencimiento.asc().nulls_last()).all())


def obtener_por_asignado(
    db: Session, usuario_id: int, estado: str | None = None, cliente_id: int | None = None, incluir_equipo: bool = False
) -> list[Tarea]:
    permiso = Tarea.usuario_asignado_id == usuario_id
    if incluir_equipo:
        permiso = or_(permiso, tarea_compartida(usuario_id))
    query = db.query(Tarea).options(*_RELACIONES_PARA_LISTADO).filter(permiso)
    if estado:
        query = query.filter(Tarea.estado == estado)
    if cliente_id is not None:
        query = query.filter(Tarea.cliente_id == cliente_id)
    return cargar_aportantes_tareas(db, query.order_by(Tarea.fecha_vencimiento.asc().nulls_last()).all())


def obtener_por_id(db: Session, tarea_id: int, cargar_aportes=True) -> Tarea | None:
    tarea = db.query(Tarea).options(*_RELACIONES_PARA_LISTADO).filter(Tarea.id == tarea_id).first()
    if tarea and cargar_aportes:
        cargar_aportantes_tareas(db, [tarea])
    return tarea


def guardar(db: Session, tarea: Tarea) -> Tarea:
    db.add(tarea)
    db.commit()
    db.refresh(tarea)
    cargar_aportantes_tareas(db, [tarea])
    return tarea


def eliminar(db: Session, tarea: Tarea) -> None:
    db.delete(tarea)
    db.commit()
