from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.models.usuario import Usuario
from app.schemas.categoria_tarea import CategoriaTareaCrear, CategoriaTareaEditar, CategoriaTareaRespuesta
from app.services import categoria_tarea_service

# "Tareas frecuentes" en el frontend. Las administra el Gerente; las
# trabajadoras solo las LEEN, porque ahora también se crean sus propias tareas
# y les sirven de plantilla. El Administrador no las necesita.
router = APIRouter(prefix="/api/v1/categorias-tarea", tags=["Tareas frecuentes"])


@router.get("", response_model=list[CategoriaTareaRespuesta])
def listar_categorias(
    solo_activas: bool = False, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)
):
    if usuario.rol.codigo == "administrador":
        raise HTTPException(status_code=403, detail="Tu rol no trabaja con tareas")
    return categoria_tarea_service.listar(db, solo_activas)


@router.post("", response_model=CategoriaTareaRespuesta, status_code=201)
def crear_categoria(
    datos: CategoriaTareaCrear, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_permiso("plantillas_archivos"))
):
    return categoria_tarea_service.crear(db, datos, usuario_actual)


@router.put("/{categoria_id}", response_model=CategoriaTareaRespuesta)
def editar_categoria(
    categoria_id: int,
    datos: CategoriaTareaEditar,
    db: Session = Depends(get_db),
    usuario_actual: Usuario = Depends(requerir_permiso("plantillas_archivos")),
):
    return categoria_tarea_service.editar(db, categoria_id, datos, usuario_actual)


@router.patch("/{categoria_id}/desactivar", response_model=CategoriaTareaRespuesta)
def desactivar_categoria(
    categoria_id: int, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_permiso("plantillas_archivos"))
):
    return categoria_tarea_service.cambiar_estado(db, categoria_id, False, usuario_actual)


@router.patch("/{categoria_id}/activar", response_model=CategoriaTareaRespuesta)
def activar_categoria(
    categoria_id: int, db: Session = Depends(get_db), usuario_actual: Usuario = Depends(requerir_permiso("plantillas_archivos"))
):
    return categoria_tarea_service.cambiar_estado(db, categoria_id, True, usuario_actual)
