from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.usuario import Usuario
from app.schemas.notificacion import NotificacionRespuesta
from app.services import notificacion_service

router = APIRouter(prefix="/api/v1/notificaciones", tags=["Notificaciones"])


@router.get("", response_model=list[NotificacionRespuesta])
def listar_notificaciones(
    solo_no_leidas: bool = False,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return notificacion_service.listar_notificaciones(db, usuario.id, solo_no_leidas)


@router.patch("/{notificacion_id}/leer", response_model=NotificacionRespuesta)
def marcar_leida(
    notificacion_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    notificacion = notificacion_service.marcar_como_leida(db, notificacion_id, usuario.id)
    if notificacion is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notificación no encontrada")
    return notificacion


@router.delete("/{notificacion_id}", status_code=204)
def eliminar_notificacion(
    notificacion_id: int,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    borrada = notificacion_service.eliminar_notificacion(db, notificacion_id, usuario.id)
    if not borrada:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notificación no encontrada")
