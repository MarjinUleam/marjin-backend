from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.auditoria import Auditoria
from app.models.categoria_tarea import CategoriaTarea
from app.models.usuario import Usuario
from app.schemas.categoria_tarea import CategoriaTareaCrear, CategoriaTareaEditar


def listar(db: Session, solo_activas: bool = False) -> list[CategoriaTarea]:
    query = db.query(CategoriaTarea)
    if solo_activas:
        query = query.filter(CategoriaTarea.activo == True)  # noqa: E712
    return query.order_by(CategoriaTarea.nombre).all()


def _obtener_o_404(db: Session, categoria_id: int) -> CategoriaTarea:
    categoria = db.query(CategoriaTarea).filter(CategoriaTarea.id == categoria_id).first()
    if categoria is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarea frecuente no encontrada")
    return categoria


def crear(db: Session, datos: CategoriaTareaCrear, usuario_actual: Usuario) -> CategoriaTarea:
    categoria = CategoriaTarea(**datos.model_dump())
    db.add(categoria)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ya existe una tarea frecuente con ese nombre")
    db.refresh(categoria)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="crear", tabla_afectada="categoria_tareas",
        registro_id=categoria.id, detalle=f'Se creó la tarea frecuente "{categoria.nombre}"',
    ))
    db.commit()
    return categoria


def editar(db: Session, categoria_id: int, datos: CategoriaTareaEditar, usuario_actual: Usuario) -> CategoriaTarea:
    categoria = _obtener_o_404(db, categoria_id)
    for campo, valor in datos.model_dump(exclude_unset=True).items():
        setattr(categoria, campo, valor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Ya existe una tarea frecuente con ese nombre")
    db.refresh(categoria)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="categoria_tareas",
        registro_id=categoria.id, detalle=f'Se editó la tarea frecuente "{categoria.nombre}"',
    ))
    db.commit()
    return categoria


def cambiar_estado(db: Session, categoria_id: int, activo: bool, usuario_actual: Usuario) -> CategoriaTarea:
    """
    No se ofrece borrado permanente: tareas ya creadas pueden apuntar a esta
    categoría (Tarea.categoria_id), y borrarla de verdad rompería ese
    historial. Desactivarla alcanza para sacarla de la lista de sugerencias
    sin perder nada.
    """
    categoria = _obtener_o_404(db, categoria_id)
    categoria.activo = activo
    db.commit()
    db.refresh(categoria)

    db.add(Auditoria(
        usuario_id=usuario_actual.id, accion="editar", tabla_afectada="categoria_tareas",
        registro_id=categoria.id,
        detalle=f'Se {"activó" if activo else "desactivó"} la tarea frecuente "{categoria.nombre}"',
    ))
    db.commit()
    return categoria
