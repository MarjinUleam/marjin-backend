from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import requerir_administrador
from app.models.auditoria import Auditoria
from app.schemas.auditoria import AuditoriaRespuesta

router = APIRouter(prefix="/api/v1/auditoria", tags=["Auditoría"], dependencies=[Depends(requerir_administrador)])


@router.get("", response_model=list[AuditoriaRespuesta])
def listar_auditoria(
    usuario_id: int | None = None,
    accion: str | None = None,
    tabla_afectada: str | None = None,
    db: Session = Depends(get_db),
):
    query = db.query(Auditoria)
    if usuario_id:
        query = query.filter(Auditoria.usuario_id == usuario_id)
    if accion:
        query = query.filter(Auditoria.accion == accion)
    if tabla_afectada:
        query = query.filter(Auditoria.tabla_afectada == tabla_afectada)

    return query.order_by(Auditoria.fecha.desc()).limit(500).all()
