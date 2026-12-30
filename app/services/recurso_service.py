from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permisos import puede
from app.core.security import agregar_token_a_url
from app.core.storage import eliminar_archivo
from app.models.recurso_compartido import PermisoRecurso, RecursoCompartido
from app.models.usuario import Usuario
from app.schemas.recurso import RecursoRespuesta


def listar_recursos_visibles(db: Session, usuario_actual: Usuario) -> list[RecursoRespuesta]:
    """
    El gerente ve todos los recursos; un trabajador solo los que tiene
    permiso explícito (un administrador tampoco tiene permisos por defecto,
    así que naturalmente no ve ninguno).
    """
    if puede(usuario_actual, "plantillas_archivos"):
        recursos = db.query(RecursoCompartido).all()
    else:
        recursos = (
            db.query(RecursoCompartido)
            .join(PermisoRecurso, PermisoRecurso.recurso_id == RecursoCompartido.id)
            .filter(PermisoRecurso.usuario_id == usuario_actual.id)
            .all()
        )

    return [
        RecursoRespuesta(
            id=r.id,
            nombre=r.nombre,
            archivo_url=agregar_token_a_url(r.archivo_url),
            subido_por_id=r.subido_por_id,
            fecha=r.fecha,
        )
        for r in recursos
    ]


def crear_recurso(db: Session, nombre: str, archivo_url: str, usuario_actual: Usuario) -> RecursoCompartido:
    """Solo el Gerente puede subir recursos generales (se valida en el router)."""
    recurso = RecursoCompartido(nombre=nombre, archivo_url=archivo_url, subido_por_id=usuario_actual.id)
    db.add(recurso)
    db.commit()
    db.refresh(recurso)
    return recurso


def otorgar_permiso(db: Session, recurso_id: int, usuario_id: int, tipo_permiso: str) -> PermisoRecurso:
    """Solo el Gerente puede otorgar permisos (se valida en el router)."""
    recurso = db.query(RecursoCompartido).filter(RecursoCompartido.id == recurso_id).first()
    if recurso is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurso no encontrado")

    usuario = db.get(Usuario, usuario_id)
    if usuario is None or not usuario.activo:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Selecciona un usuario activo")

    existente = (
        db.query(PermisoRecurso)
        .filter(PermisoRecurso.recurso_id == recurso_id, PermisoRecurso.usuario_id == usuario_id)
        .first()
    )
    if existente:
        existente.tipo_permiso = tipo_permiso
        db.commit()
        db.refresh(existente)
        return existente

    permiso = PermisoRecurso(recurso_id=recurso_id, usuario_id=usuario_id, tipo_permiso=tipo_permiso)
    db.add(permiso)
    db.commit()
    db.refresh(permiso)
    return permiso


def eliminar_recurso(db: Session, recurso_id: int) -> None:
    """Solo el Gerente puede borrar recursos (se valida en el router)."""
    recurso = db.query(RecursoCompartido).filter(RecursoCompartido.id == recurso_id).first()
    if recurso is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recurso no encontrado")

    eliminar_archivo(recurso.archivo_url)
    # Los permisos no tienen borrado en cascada a nivel de base — hay que
    # borrarlos antes que el recurso o la FK lo impide.
    db.query(PermisoRecurso).filter(PermisoRecurso.recurso_id == recurso_id).delete()
    db.delete(recurso)
    db.commit()
