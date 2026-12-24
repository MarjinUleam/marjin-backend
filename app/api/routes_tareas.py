from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, requerir_permiso
from app.models.comentario_tarea import ComentarioTarea
from app.models.historial_tarea import HistorialTarea
from app.models.usuario import Usuario
from app.schemas.tarea import (
    ComentarioCrear,
    ComentarioRespuesta,
    ClienteDeclaracionOpcion,
    HistorialRespuesta,
    TareaCambiarEstado,
    TareaChecklist,
    TareaCrear,
    TareaDeclarar,
    TareaEditar,
    TareaObservacion,
    TareaReasignar,
    TareaRespuesta,
    TrabajadorOpcion,
)
from app.services import tarea_service

router = APIRouter(prefix="/api/v1/tareas", tags=["Tareas"])


@router.get("", response_model=list[TareaRespuesta])
def listar_tareas(
    estado: str | None = None,
    cliente_id: int | None = None,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.listar_tareas_visibles(db, usuario, estado, cliente_id)


@router.get("/opciones/trabajadores", response_model=list[TrabajadorOpcion])
def listar_trabajadores_para_reasignar(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    if usuario.rol.codigo == "administrador":
        raise HTTPException(status_code=403, detail="Tu rol no trabaja con tareas")
    return tarea_service.listar_trabajadores_activos(db)


@router.get("/opciones/clientes-declaraciones", response_model=list[ClienteDeclaracionOpcion])
def clientes_para_declaraciones(db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return tarea_service.listar_clientes_para_declaraciones(db, usuario)


@router.get("/{tarea_id}", response_model=TareaRespuesta)
def obtener_tarea(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return tarea_service.obtener_tarea_o_404(db, tarea_id, usuario)


# Crear y editar ya no son solo del Gerente: una trabajadora crea (y edita)
# sus propias tareas. Quién puede qué lo valida tarea_service.
@router.post("", response_model=TareaRespuesta, status_code=201)
def crear_tarea(datos: TareaCrear, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return tarea_service.crear_tarea(db, datos, usuario)


@router.put("/{tarea_id}", response_model=TareaRespuesta)
def editar_tarea(
    tarea_id: int,
    datos: TareaEditar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.editar_tarea(db, tarea_id, datos, usuario)


@router.patch("/{tarea_id}/completar", response_model=TareaRespuesta)
def completar_tarea(
    tarea_id: int,
    datos: TareaObservacion = Body(default_factory=TareaObservacion),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.completar_tarea(db, tarea_id, usuario, datos.observacion)


@router.patch("/{tarea_id}/estado", response_model=TareaRespuesta)
def cambiar_estado_tarea(
    tarea_id: int,
    datos: TareaCambiarEstado,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    """Usado por el tablero Kanban al arrastrar una tarjeta entre columnas."""
    return tarea_service.cambiar_estado(db, tarea_id, datos.estado, usuario)


@router.patch("/{tarea_id}/requisitos-listos", response_model=TareaRespuesta)
def marcar_requisitos_listos(
    tarea_id: int,
    datos: TareaObservacion = Body(default_factory=TareaObservacion),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.marcar_requisitos_listos(db, tarea_id, usuario, datos.observacion)


@router.patch("/{tarea_id}/declarar", response_model=TareaRespuesta, dependencies=[Depends(requerir_permiso("declarar"))])
def declarar_tarea(
    tarea_id: int,
    datos: TareaDeclarar = Body(default_factory=TareaDeclarar),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.declarar_tarea(db, tarea_id, usuario, datos.medio_declaracion, datos.observacion)


@router.patch("/{tarea_id}/reasignar", response_model=TareaRespuesta)
def reasignar_tarea(
    tarea_id: int,
    datos: TareaReasignar,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.reasignar_tarea(db, tarea_id, datos.nuevo_usuario_id, datos.motivo, usuario)


@router.patch("/{tarea_id}/checklist", response_model=TareaRespuesta)
def actualizar_checklist_tarea(
    tarea_id: int,
    datos: TareaChecklist,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    return tarea_service.actualizar_checklist_declaracion(db, tarea_id, datos, usuario)


@router.get("/{tarea_id}/historial", response_model=list[HistorialRespuesta])
def obtener_historial(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    return tarea_service.obtener_historial(db, tarea_id, usuario)


@router.delete("/{tarea_id}", status_code=204, dependencies=[Depends(requerir_permiso("eliminar_tareas"))])
def eliminar_tarea(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    tarea_service.eliminar_tarea(db, tarea_id, usuario)


@router.get("/{tarea_id}/comentarios", response_model=list[ComentarioRespuesta])
def listar_comentarios(tarea_id: int, db: Session = Depends(get_db), usuario: Usuario = Depends(get_current_user)):
    tarea_service.obtener_tarea_o_404(db, tarea_id, usuario)  # valida acceso
    return (
        db.query(ComentarioTarea)
        .filter(ComentarioTarea.tarea_id == tarea_id)
        .order_by(ComentarioTarea.fecha.asc())
        .all()
    )


@router.post("/{tarea_id}/comentarios", response_model=ComentarioRespuesta, status_code=201)
def agregar_comentario(
    tarea_id: int,
    datos: ComentarioCrear,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(get_current_user),
):
    # Valida acceso a la tarea reutilizando la misma regla de permisos
    tarea_service.obtener_tarea_o_404(db, tarea_id, usuario)

    comentario = ComentarioTarea(tarea_id=tarea_id, usuario_id=usuario.id, comentario=datos.comentario)
    db.add(comentario)
    db.add(HistorialTarea(tarea_id=tarea_id, usuario_id=usuario.id,
        accion="comentario", detalle="Comentario añadido a la preparación"))
    db.commit()
    db.refresh(comentario)
    return comentario
