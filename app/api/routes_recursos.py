from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.core.validaciones import texto_obligatorio
from app.core.storage import guardar_archivo
from app.models.usuario import Usuario
from app.schemas.recurso import PermisoCrear, PermisoRespuesta, RecursoRespuesta
from app.services import recurso_service

router = APIRouter(prefix="/api/v1/recursos-compartidos", tags=["Recursos Compartidos"])


@router.get("", response_model=list[RecursoRespuesta])
def listar_recursos(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return recurso_service.listar_recursos_visibles(db, usuario)


@router.post("", response_model=RecursoRespuesta, status_code=201, dependencies=[Depends(requerir_permiso("plantillas_archivos"))])
def subir_recurso(
    nombre: Annotated[texto_obligatorio(200), Query()],
    archivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    archivo_url = guardar_archivo(archivo, subcarpeta="recursos")
    return recurso_service.crear_recurso(db, nombre, archivo_url, usuario)


@router.post(
    "/{recurso_id}/permisos",
    response_model=PermisoRespuesta,
    status_code=201,
    dependencies=[Depends(requerir_permiso("plantillas_archivos"))],
)
def otorgar_permiso(recurso_id: int, datos: PermisoCrear, db: Session = Depends(get_db)):
    return recurso_service.otorgar_permiso(db, recurso_id, datos.usuario_id, datos.tipo_permiso)


@router.delete("/{recurso_id}", status_code=204, dependencies=[Depends(requerir_permiso("plantillas_archivos"))])
def eliminar_recurso(recurso_id: int, db: Session = Depends(get_db)):
    recurso_service.eliminar_recurso(db, recurso_id)
