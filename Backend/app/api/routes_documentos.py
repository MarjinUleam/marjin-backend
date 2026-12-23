from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.storage import guardar_archivo
from app.models.usuario import Usuario
from app.schemas.documento import DocumentoRespuesta
from app.services import documento_service, tarea_service

router = APIRouter(prefix="/api/v1/tareas", tags=["Documentos"])


@router.get("/{tarea_id}/documentos", response_model=list[DocumentoRespuesta])
def listar_documentos(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return documento_service.listar_documentos_de_tarea(db, tarea_id, usuario)


@router.post("/{tarea_id}/documentos", response_model=DocumentoRespuesta, status_code=201)
def subir_documento(
    tarea_id: int,
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    tarea_service.obtener_tarea_o_404(db, tarea_id, usuario)
    archivo_url = guardar_archivo(archivo, subcarpeta="documentos")
    return documento_service.subir_documento(db, tarea_id, archivo_url, archivo.filename, usuario)


@router.delete("/{tarea_id}/documentos/{documento_id}", status_code=204)
def eliminar_documento(
    tarea_id: int, documento_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)
):
    documento_service.eliminar_documento(db, tarea_id, documento_id, usuario)
