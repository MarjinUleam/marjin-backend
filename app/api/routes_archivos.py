from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import requerir_permiso
from app.schemas.archivo import ArchivoRespuesta
from app.services import archivo_service

router = APIRouter(prefix="/api/v1/archivos", tags=["Archivos"], dependencies=[Depends(requerir_permiso("plantillas_archivos"))])


@router.get("", response_model=list[ArchivoRespuesta])
def listar_archivos(
    tipo: str | None = None,
    usuario_id: int | None = None,
    db: Session = Depends(get_db),
):
    """
    Vista consolidada de todo lo que se ha subido en la app (documentos de
    tareas, comprobantes de pago y recursos compartidos). Es información de
    negocio, así que solo el Gerente puede verla (el Administrador no tiene
    visibilidad de clientes/tareas/pagos/archivos, solo de cuentas y
    dispositivos).
    """
    return archivo_service.listar_archivos(db, tipo=tipo, usuario_id=usuario_id)
